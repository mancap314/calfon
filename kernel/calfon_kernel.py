#!/usr/bin/env python3
"""
Calfon C11 Jupyter Kernel
=========================
Interactive ISO C11 kernel for JupyterLab / Jupyter Notebook designed for the
Calfon ML stack (crunch + crater + cyplot).

Primary engine: LLVM `clang-repl` in C11 mode (`-x c -std=c11`) for persistent
state across cells and fast LLVM ORC JIT execution.
Fallback / standalone engine: native C11 compiler (`cc` / `gcc` / `clang`) for
cells defining `int main(...)`, `%%compile` cells, or systems without `clang-repl`.

Rich inline display protocol:
Any C code (via `include/calfon_notebook.h`) can emit:
    \\x1eCALFON_MIME:<mime>:FILE:<path>\\x1e
and this kernel will render the PNG, SVG, or HTML inline below the cell.
"""

from __future__ import annotations

import base64
import os
import platform
import queue
import re
import select
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ipykernel.kernelbase import Kernel

MIME_MARKER_RE = re.compile(r"@@CALFON_MIME:([^:]+):FILE:([^@]+)@@")
MAIN_DEF_RE = re.compile(r"\bint\s+main\s*\(")


def _repo_root() -> Path:
    env_root = os.environ.get("CALFON_ROOT")
    if env_root:
        return Path(env_root).resolve()
    return Path(__file__).resolve().parent.parent


def _shared_lib_ext() -> str:
    sys_name = platform.system()
    if sys_name == "Darwin":
        return ".dylib"
    if sys_name == "Windows":
        return ".dll"
    return ".so"


def _find_shared_lib(lib_dir: Path, base: str) -> Optional[Path]:
    ext = _shared_lib_ext()
    bin_dir = lib_dir.parent / "bin"
    candidates = [
        lib_dir / f"lib{base}{ext}",
        lib_dir / f"{base}{ext}",
        bin_dir / f"lib{base}{ext}",
        bin_dir / f"{base}{ext}",
    ]
    for c in candidates:
        if c.exists():
            return c
    # Also check versioned .so.1 / .dylib
    for p in sorted(lib_dir.glob(f"lib{base}{ext}*")):
        if p.is_file() or p.is_symlink():
            return p
    return None


def _windows_clang_repl_flags() -> List[str]:
    """Return target and system include flags so clang-repl uses MinGW C11 headers on Windows."""
    flags: List[str] = [
        "-Xcc", "--target=x86_64-w64-mingw32",
        "-Xcc", "-D__USE_MINGW_ANSI_STDIO=0",
        "-Xcc", "-Xclang", "-Xcc", "-mstack-probe-size=1048576",
    ]

    # 1. Locate Clang's own builtin resource headers (stdbool.h, stddef.h, immintrin.h, ...)
    clang_inc: Optional[Path] = None
    conda_prefix = os.environ.get("CONDA_PREFIX")
    if conda_prefix:
        clang_lib = Path(conda_prefix) / "Library" / "lib" / "clang"
        if clang_lib.exists():
            matches = sorted(clang_lib.rglob("stdbool.h"), reverse=True)
            if matches:
                clang_inc = matches[0].parent
    if clang_inc is None:
        clang_exe = shutil.which("clang")
        if clang_exe:
            try:
                res = subprocess.run([clang_exe, "-print-resource-dir"], capture_output=True, text=True, timeout=5)
                if res.returncode == 0 and res.stdout.strip():
                    cand = Path(res.stdout.strip()) / "include"
                    if (cand / "stdbool.h").exists():
                        clang_inc = cand
            except Exception:
                pass
    if clang_inc is not None:
        flags.extend(["-Xcc", "-isystem", "-Xcc", str(clang_inc).replace("\\", "/")])

    # 2. Locate MinGW-w64 CRT headers (stdio.h, windows.h, pthread.h, ...)
    mingw_inc: Optional[Path] = None
    gcc_exe = shutil.which("gcc")
    if gcc_exe:
        # Typical layout: <root>/bin/gcc.exe -> <root>/x86_64-w64-mingw32/include
        mingw_root = Path(gcc_exe).resolve().parent.parent
        for rel in ("x86_64-w64-mingw32/include", "include"):
            cand = mingw_root / rel
            if (cand / "stdio.h").exists():
                mingw_inc = cand
                break
    if mingw_inc is None:
        for fallback in (
            Path("C:/ProgramData/mingw64/mingw64/x86_64-w64-mingw32/include"),
            Path("C:/msys64/mingw64/include"),
            Path("C:/msys64/ucrt64/include"),
        ):
            if (fallback / "stdio.h").exists():
                mingw_inc = fallback
                break
    if mingw_inc is not None:
        flags.extend(["-Xcc", "-isystem", "-Xcc", str(mingw_inc).replace("\\", "/")])

    return flags


def _strip_line_comment(line: str) -> str:
    """Strip // comments outside string/char literals so lines can be safely joined."""
    in_str = False
    in_chr = False
    esc = False
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if esc:
            esc = False
        elif ch == "\\" and (in_str or in_chr):
            esc = True
        elif ch == '"' and not in_chr:
            in_str = not in_str
        elif ch == "'" and not in_str:
            in_chr = not in_chr
        elif not in_str and not in_chr and ch == "/" and i + 1 < n and line[i + 1] == "/":
            return line[:i]
        i += 1
    return line


_TOP_DECL_INIT_RE = re.compile(
    r"^(?P<type>(?:(?:const|volatile|unsigned|signed|long|short|struct|enum)\s+)*[A-Za-z_]\w*(?:\s*\*+)?\s+)"
    r"(?P<stars>\**\s*)(?P<name>[A-Za-z_]\w*)(?P<arr>\s*\[[^\]]*\])?\s*=\s*(?P<rhs>.+);$"
)
_TOP_DECL_PLAIN_RE = re.compile(
    r"^(?P<type>(?:(?:const|volatile|unsigned|signed|long|short|struct|enum)\s+)*[A-Za-z_]\w*(?:\s*\*+)?\s+)"
    r"(?P<stars>\**\s*)(?P<name>[A-Za-z_]\w*)(?P<arr>\s*\[[^\]]*\])?\s*;$"
)
_C_KEYWORDS = {
    "return", "if", "else", "for", "while", "do", "switch", "case", "default",
    "break", "continue", "goto", "sizeof", "typedef", "extern", "static",
}


def _split_c11_statements(text: str) -> List[str]:
    """Split top-level C statements on ';' outside (), {}, [], and quotes."""
    stmts: List[str] = []
    cur: List[str] = []
    depth_paren = depth_brace = depth_brack = 0
    in_str = in_chr = esc = False
    for ch in text:
        cur.append(ch)
        if esc:
            esc = False
            continue
        if ch == "\\" and (in_str or in_chr):
            esc = True
            continue
        if ch == '"' and not in_chr:
            in_str = not in_str
            continue
        if ch == "'" and not in_str:
            in_chr = not in_chr
            continue
        if in_str or in_chr:
            continue
        if ch == "(":
            depth_paren += 1
        elif ch == ")":
            depth_paren = max(0, depth_paren - 1)
        elif ch == "{":
            depth_brace += 1
        elif ch == "}":
            depth_brace = max(0, depth_brace - 1)
            if depth_brace == 0 and depth_paren == 0 and depth_brack == 0:
                s = "".join(cur).strip()
                first_tok = s.split(None, 1)[0].split("(", 1)[0] if s else ""
                # Control-flow blocks and function definitions end at '}' (no trailing ';')
                if first_tok in ("for", "while", "if", "else", "switch") or (
                    not s.startswith(("struct ", "enum ", "typedef ", "union "))
                    and "=" not in s.split("{", 1)[0]
                ):
                    stmts.append(s)
                    cur.clear()
        elif ch == "[":
            depth_brack += 1
        elif ch == "]":
            depth_brack = max(0, depth_brack - 1)
        elif ch == ";" and depth_paren == 0 and depth_brace == 0 and depth_brack == 0:
            s = "".join(cur).strip()
            if s:
                stmts.append(s)
            cur.clear()
    rem = "".join(cur).strip()
    if rem:
        stmts.append(rem)
    return stmts


def _has_top_level_comma(expr: str) -> bool:
    depth = 0
    in_str = in_chr = esc = False
    for ch in expr:
        if esc:
            esc = False
            continue
        if ch == "\\" and (in_str or in_chr):
            esc = True
            continue
        if ch == '"' and not in_chr:
            in_str = not in_str
            continue
        if ch == "'" and not in_str:
            in_chr = not in_chr
            continue
        if in_str or in_chr:
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            return True
    return False


def _rewrite_c11_file_scope_decl(stmt: str, declared: Optional[set] = None) -> str:
    """In ISO C11 file scope:
    1. Rewrite `Type x = runtime_expr;` to `Type x; x = runtime_expr;`.
    2. If `declared` is provided and `x` was already declared in an earlier cell
       (e.g. when re-running a cell), avoid C11 redefinition errors by reusing `x`.
    """
    m = _TOP_DECL_INIT_RE.match(stmt)
    if m:
        type_part = m.group("type")
        first_word = type_part.strip().split()[0]
        if first_word in _C_KEYWORDS:
            return stmt
        stars = m.group("stars")
        name = m.group("name")
        arr = (m.group("arr") or "").strip()
        rhs = m.group("rhs").strip()

        if _has_top_level_comma(rhs):
            if declared is not None:
                key = f"__multi__:{stmt}"
                if key in declared:
                    return ""
                declared.add(key)
            return stmt

        is_const_scalar = type_part.lstrip().startswith("const ") and not (stars.strip() or "*" in type_part)
        is_const_init = (
            rhs.startswith("{")
            or rhs in ("NULL", "true", "false")
            or bool(re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?[uUlLfF]*", rhs))
            or (rhs.startswith('"') and rhs.endswith('"'))
        )

        already = declared is not None and name in declared
        if declared is not None:
            declared.add(name)

        if arr or is_const_scalar:
            return "" if already else stmt

        if already:
            return f"{name} = {rhs};"
        if is_const_init:
            return stmt
        return f"{type_part}{stars}{name}; {name} = {rhs};"

    mp = _TOP_DECL_PLAIN_RE.match(stmt)
    if mp and declared is not None:
        first_word = mp.group("type").strip().split()[0]
        if first_word not in _C_KEYWORDS:
            name = mp.group("name")
            if name in declared:
                return ""
            declared.add(name)
    return stmt


def _strip_block_comments(text: str) -> str:
    """Strip /* ... */ comments outside string/char literals."""
    out: List[str] = []
    in_str = in_chr = esc = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if esc:
            out.append(ch)
            esc = False
            i += 1
            continue
        if ch == "\\" and (in_str or in_chr):
            out.append(ch)
            esc = True
            i += 1
            continue
        if ch == '"' and not in_chr:
            in_str = not in_str
            out.append(ch)
            i += 1
            continue
        if ch == "'" and not in_str:
            in_chr = not in_chr
            out.append(ch)
            i += 1
            continue
        if not in_str and not in_chr and ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            if end == -1:
                break
            out.append(" ")
            i = end + 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _format_repl_payload(code: str, declared: Optional[set] = None) -> str:
    """Convert multi-line C11 cell code into clang-repl-friendly lines."""
    code = _strip_block_comments(code)
    out: List[str] = []
    buf: List[str] = []

    def flush_buf() -> None:
        if not buf:
            return
        joined = " ".join(buf)
        buf.clear()
        for stmt in _split_c11_statements(joined):
            rewritten = _rewrite_c11_file_scope_decl(stmt, declared)
            if rewritten:
                out.append(rewritten)

    for raw_line in code.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            flush_buf()
            out.append(stripped)
        else:
            cleaned = _strip_line_comment(raw_line).strip()
            if cleaned:
                buf.append(cleaned)
    flush_buf()
    return "\n".join(out)


class ClangReplSession:
    """Manages a persistent `clang-repl` subprocess in ISO C11 mode."""

    def __init__(self, repo_root: Path):
        self.repo_root = repo_root
        self.proc: Optional[subprocess.Popen[str]] = None
        self._stdout_q: queue.Queue[str] = queue.Queue()
        self._stderr_q: queue.Queue[str] = queue.Queue()
        self._threads: List[threading.Thread] = []
        self._loaded_libs: List[str] = []
        self._declared_vars: set = set()
        self._tmp_dir: Path = Path(tempfile.mkdtemp(prefix="calfon_session_"))

    def is_alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self) -> Tuple[bool, str]:
        self.stop()
        self._declared_vars.clear()
        self._tmp_dir.mkdir(parents=True, exist_ok=True)
        clang_repl = shutil.which("clang-repl")
        if not clang_repl:
            return False, "clang-repl not found in PATH"

        inc_root = self.repo_root / "include"
        inc_calfon = self.repo_root / ".calfon" / "include"
        lib_dir = self.repo_root / ".calfon" / "lib"

        cmd = [
            clang_repl,
            "-Xcc", "-x",
            "-Xcc", "c",
            "-Xcc", "-std=c11",
            "-Xcc", "-Wno-dollar-in-identifier-extension",
            "-Xcc", "-Wno-initializer-overrides",
            "-Xcc", f"-I{str(inc_root).replace(os.sep, '/')}",
            "-Xcc", f"-I{str(inc_calfon).replace(os.sep, '/')}",
            "-Xcc", "-DCALFON_INTERACTIVE=1",
        ]
        if platform.system() == "Windows":
            cmd.extend(_windows_clang_repl_flags())

        env = os.environ.copy()
        lib_str = str(lib_dir)
        bin_str = str(self.repo_root / ".calfon" / "bin")
        if platform.system() == "Darwin":
            env["DYLD_LIBRARY_PATH"] = f"{lib_str}:{env.get('DYLD_LIBRARY_PATH', '')}".rstrip(":")
        elif platform.system() == "Windows":
            conda_bin = str(Path(os.environ.get("CONDA_PREFIX", "")) / "Library" / "bin")
            env["PATH"] = f"{bin_str};{lib_str};{conda_bin};{env.get('PATH', '')}"
        else:
            env["LD_LIBRARY_PATH"] = f"{lib_str}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
        env["CALFON_ROOT"] = str(self.repo_root)
        env["CALFON_TMP_DIR"] = str(self._tmp_dir).replace("\\", "/")

        try:
            self.proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                env=env,
            )
        except OSError as exc:
            return False, f"Failed to launch clang-repl: {exc}"

        self._stdout_q = queue.Queue()
        self._stderr_q = queue.Queue()
        self._threads = [
            threading.Thread(target=self._reader, args=(self.proc.stdout, self._stdout_q), daemon=True),
            threading.Thread(target=self._reader, args=(self.proc.stderr, self._stderr_q), daemon=True),
        ]
        for t in self._threads:
            t.start()

        # Pre-load shared libraries (crunch, crater, cyplot)
        self._loaded_libs = []
        for lib_name in ("crunch", "crater", "cyplot"):
            lib_path = _find_shared_lib(lib_dir, lib_name)
            if lib_path:
                lib_arg = str(lib_path).replace("\\", "/")
                self._send_raw(f"%lib {lib_arg}\n")
                self._loaded_libs.append(lib_path.name)

        # Synchronize initial startup & unbuffer stdout/stderr on Windows pipes
        if platform.system() == "Windows":
            chkstk = (
                '__attribute__((naked)) void ___chkstk_ms(void) { '
                '__asm__("pushq %rcx; pushq %rax; cmpq $0x1000, %rax; leaq 24(%rsp), %rcx; jb 2f; '
                '1: subq $0x1000, %rcx; orq $0, (%rcx); subq $0x1000, %rax; cmpq $0x1000, %rax; ja 1b; '
                '2: subq %rax, %rcx; orq $0, (%rcx); popq %rax; popq %rcx; ret"); }'
            )
            startup_code = f"#include <stdio.h>\n#include <io.h>\n{chkstk}"
        else:
            startup_code = "#include <stdio.h>"
        ok, _, err = self.run_code(startup_code, marker_id=0, timeout=15.0)
        if not ok:
            self.stop()
            return False, f"clang-repl C11 startup failed: {err}"
        return True, f"clang-repl C11 ready (loaded: {', '.join(self._loaded_libs) or 'none'})"

    def _reader(self, pipe, q: queue.Queue[str]) -> None:
        try:
            for line in iter(pipe.readline, ""):
                q.put(line)
        except Exception:
            pass

    def _send_raw(self, text: str) -> None:
        assert self.proc is not None and self.proc.stdin is not None
        self.proc.stdin.write(text)
        self.proc.stdin.flush()

    def _drain_queue(self, q: queue.Queue[str]) -> str:
        parts: List[str] = []
        while True:
            try:
                parts.append(q.get_nowait())
            except queue.Empty:
                break
        return "".join(parts)

    def run_code(self, code: str, marker_id: int, timeout: float = 120.0) -> Tuple[bool, str, str]:
        if not self.is_alive():
            return False, "", "clang-repl process is not running."

        # Clear stale buffered output
        self._drain_queue(self._stdout_q)
        self._drain_queue(self._stderr_q)

        marker = f"__CALFON_EOC_{marker_id}__"
        # Feed code followed by a deterministic unbuffered marker
        formatted = _format_repl_payload(code, self._declared_vars)
        payload = (formatted + "\n") if formatted else ""
        if platform.system() == "Windows":
            marker_line = f"\\n{marker}\\n"
            payload += f'fflush(NULL); _write(1, "{marker_line}", {len(marker) + 2});\n'
        else:
            payload += f'printf("\\n{marker}\\n"); fflush(stdout);\n'
        self._send_raw(payload)

        stdout_lines: List[str] = []
        stderr_lines: List[str] = []
        deadline = time.monotonic() + timeout
        found_marker = False

        while time.monotonic() < deadline:
            if not self.is_alive():
                stderr_lines.append(self._drain_queue(self._stderr_q))
                stdout_lines.append(self._drain_queue(self._stdout_q))
                return False, "".join(stdout_lines), "".join(stderr_lines) + "\n[calfon] clang-repl exited unexpectedly."

            try:
                line = self._stdout_q.get(timeout=0.05)
                if marker in line:
                    before = line.replace(marker, "")
                    # Strip clang-repl prompt prefix if present
                    before = re.sub(r"^(clang-repl>\s*)+", "", before)
                    if before.strip():
                        stdout_lines.append(before)
                    found_marker = True
                    break
                cleaned = re.sub(r"^(clang-repl>\s*)+", "", line)
                stdout_lines.append(cleaned)
            except queue.Empty:
                pass

            # Collect any stderr lines
            err_chunk = self._drain_queue(self._stderr_q)
            if err_chunk:
                stderr_lines.append(err_chunk)

        # Brief settle to capture trailing stderr
        time.sleep(0.02)
        stderr_lines.append(self._drain_queue(self._stderr_q))

        if not found_marker:
            return False, "".join(stdout_lines), "".join(stderr_lines) + "\n[calfon] Execution timed out."

        stderr_text = "".join(stderr_lines)
        has_error = "error:" in stderr_text
        return (not has_error), "".join(stdout_lines), stderr_text

    def stop(self) -> None:
        if self.proc is not None:
            try:
                if self.proc.poll() is None:
                    if platform.system() == "Windows":
                        # Avoid Windows DLL loader-lock deadlock in atexit pthread_join
                        self.proc.kill()
                    else:
                        self.proc.terminate()
                        self.proc.wait(timeout=2)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None


class CalfonKernel(Kernel):
    implementation = "calfon_c"
    implementation_version = "0.1.0"
    language = "c"
    language_version = "C11"
    language_info = {
        "name": "c",
        "mimetype": "text/x-csrc",
        "file_extension": ".c",
        "codemirror_mode": "text/x-csrc",
        "pygments_lexer": "c",
    }
    banner = "Calfon C11 Kernel — Interactive C11 for crunch + crater + cyplot"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.repo_root = _repo_root()
        self.engine_pref = os.environ.get("CALFON_KERNEL_ENGINE", "auto").lower()
        self.repl = ClangReplSession(self.repo_root)
        self.repl_ready = False
        self._exec_seq = 0
        self._cc_headers: List[str] = []
        self._cc_history: List[str] = []

        if self.engine_pref in ("auto", "clang-repl"):
            ok, _ = self.repl.start()
            self.repl_ready = ok

    def _emit_stream(self, name: str, text: str) -> None:
        if text:
            self.send_response(self.iopub_socket, "stream", {"name": name, "text": text})

    def _process_output(self, stdout: str, stderr: str) -> None:
        clean_lines: List[str] = []
        for line in stdout.splitlines(keepends=True):
            m = MIME_MARKER_RE.search(line)
            if m:
                mime_type = m.group(1).strip()
                file_path = Path(m.group(2).strip())
                self._display_mime_file(mime_type, file_path)
                remainder = MIME_MARKER_RE.sub("", line)
                if remainder.strip():
                    clean_lines.append(remainder)
            else:
                clean_lines.append(line)

        clean_stdout = "".join(clean_lines)
        if clean_stdout:
            self._emit_stream("stdout", clean_stdout)
        if stderr:
            self._emit_stream("stderr", stderr)

    def _display_mime_file(self, mime_type: str, file_path: Path) -> None:
        if not file_path.exists():
            self._emit_stream("stderr", f"[calfon] Display file not found: {file_path}\n")
            return
        try:
            if mime_type == "image/png":
                data = base64.b64encode(file_path.read_bytes()).decode("ascii")
                bundle = {"image/png": data, "text/plain": f"<PNG image: {file_path.name}>"}
            elif mime_type == "image/svg+xml":
                svg_text = file_path.read_text(encoding="utf-8", errors="replace")
                bundle = {"image/svg+xml": svg_text, "text/plain": f"<SVG graphic: {file_path.name}>"}
            elif mime_type == "text/html":
                html_text = file_path.read_text(encoding="utf-8", errors="replace")
                bundle = {"text/html": html_text, "text/plain": "<HTML output>"}
            else:
                text = file_path.read_text(encoding="utf-8", errors="replace")
                bundle = {mime_type: text}

            self.send_response(
                self.iopub_socket,
                "display_data",
                {"data": bundle, "metadata": {}},
            )
        finally:
            if file_path.name.startswith("calfon_tmp_"):
                try:
                    file_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _compile_and_run_cc(self, code: str, standalone: bool = False) -> Tuple[bool, str, str]:
        if platform.system() == "Windows":
            compiler = shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
        else:
            compiler = shutil.which("clang") or shutil.which("gcc") or shutil.which("cc")
        if not compiler:
            return False, "", "No C11 compiler (gcc, clang, cc) found in PATH."

        inc_root = self.repo_root / "include"
        inc_calfon = self.repo_root / ".calfon" / "include"
        lib_dir = self.repo_root / ".calfon" / "lib"

        # If standalone or `int main(` is present, compile the cell directly
        cell_headers: List[str] = []
        cell_body: List[str] = []
        if standalone or MAIN_DEF_RE.search(code):
            source = code
        else:
            for line in code.splitlines():
                stripped = line.lstrip()
                if stripped.startswith(("#include", "#define", "#undef", "#pragma")):
                    cell_headers.append(line)
                else:
                    cell_body.append("    " + line)

            all_headers = list(dict.fromkeys(self._cc_headers + cell_headers))
            # Replay prior cells silently before executing the current cell so
            # variables/tables/models declared in earlier cells remain in scope.
            start_marker = "__CALFON_CELL_START__"
            parts: List[str] = list(all_headers)
            parts.append("#include <stdio.h>")
            parts.append("#include <stdlib.h>")
            if platform.system() == "Windows":
                parts.append("#define WIN32_LEAN_AND_MEAN")
                parts.append("#include <windows.h>")
            parts.append("int main(void) {")
            if self._cc_history:
                parts.append("    /* Replay prior cells */")
                for prev in self._cc_history:
                    parts.append(prev)
            parts.append(f'    fflush(stdout); printf("\\n{start_marker}\\n"); fflush(stdout);')
            parts.extend(cell_body)
            parts.append("    fflush(stdout); fflush(stderr);")
            if platform.system() == "Windows":
                parts.append("    TerminateProcess(GetCurrentProcess(), 0);")
            parts.append("    return 0;")
            parts.append("}")
            source = "\n".join(parts) + "\n"

        with tempfile.TemporaryDirectory(prefix="calfon_cc_") as tmpdir:
            src_path = Path(tmpdir) / "cell.c"
            bin_path = Path(tmpdir) / ("cell.exe" if platform.system() == "Windows" else "cell")
            src_path.write_text(source, encoding="utf-8")

            cmd = [
                compiler,
                "-std=c11",
                "-O2",
                "-Wno-initializer-overrides",
                f"-I{inc_root}",
                f"-I{inc_calfon}",
                str(src_path),
                "-o", str(bin_path),
                f"-L{lib_dir}",
            ]
            if "clang" in Path(compiler).name.lower():
                cmd.append("-Wno-dollar-in-identifier-extension")
            if platform.system() != "Windows":
                cmd.append(f"-Wl,-rpath,{lib_dir}")

            # Link available Calfon shared/static libraries
            for lib_name in ("crater", "crunch", "cyplot"):
                if (
                    _find_shared_lib(lib_dir, lib_name)
                    or (lib_dir / f"lib{lib_name}.a").exists()
                    or (lib_dir / f"lib{lib_name}.dll.a").exists()
                ):
                    cmd.append(f"-l{lib_name}")
            if platform.system() != "Windows":
                cmd.extend(["-lpthread", "-lm"])
            else:
                cmd.append("-lm")

            comp = subprocess.run(cmd, capture_output=True, text=True)
            if comp.returncode != 0:
                return False, comp.stdout, comp.stderr

            env = os.environ.copy()
            env["CALFON_ROOT"] = str(self.repo_root)
            env["CALFON_TMP_DIR"] = str(self.repl._tmp_dir).replace("\\", "/")
            if platform.system() == "Darwin":
                env["DYLD_LIBRARY_PATH"] = f"{lib_dir}:{env.get('DYLD_LIBRARY_PATH', '')}".rstrip(":")
            elif platform.system() == "Windows":
                bin_str = str(self.repo_root / ".calfon" / "bin")
                conda_bin = str(Path(os.environ.get("CONDA_PREFIX", "")) / "Library" / "bin")
                env["PATH"] = f"{bin_str};{lib_dir};{conda_bin};{env.get('PATH', '')}"
            else:
                env["LD_LIBRARY_PATH"] = f"{lib_dir}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")

            run = subprocess.run([str(bin_path)], capture_output=True, text=True, env=env)
            stdout = run.stdout
            if not (standalone or MAIN_DEF_RE.search(code)):
                marker_tok = "__CALFON_CELL_START__\n"
                if marker_tok in stdout:
                    before_part, stdout = stdout.split(marker_tok, 1)
                    # Clean up any temp display files created during silent replay
                    for m in MIME_MARKER_RE.finditer(before_part):
                        p = Path(m.group(2).strip())
                        if p.name.startswith("calfon_tmp_"):
                            try:
                                p.unlink(missing_ok=True)
                            except OSError:
                                pass
                if run.returncode == 0:
                    for h in cell_headers:
                        if h not in self._cc_headers:
                            self._cc_headers.append(h)
                    if cell_body:
                        self._cc_history.append("\n".join(cell_body))
            return run.returncode == 0, stdout, run.stderr

    def do_execute(
        self,
        code: str,
        silent: bool,
        store_history: bool = True,
        user_expressions=None,
        allow_stdin: bool = False,
    ):
        stripped = code.strip()
        if not stripped:
            return {"status": "ok", "execution_count": self.execution_count, "payload": [], "user_expressions": {}}

        # Line / cell magics
        first_line = stripped.splitlines()[0].strip()
        if first_line == "%reset":
            self._cc_headers.clear()
            self._cc_history.clear()
            if self.engine_pref in ("auto", "clang-repl"):
                ok, msg = self.repl.start()
                self.repl_ready = ok
            else:
                msg = "C11 session cleared"
            if not silent:
                self._emit_stream("stdout", f"[calfon] Interpreter reset: {msg}\n")
            return {"status": "ok", "execution_count": self.execution_count, "payload": [], "user_expressions": {}}

        if first_line.startswith("%%save "):
            target = Path(first_line[len("%%save "):].strip())
            body = "\n".join(stripped.splitlines()[1:]) + "\n"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
            if not silent:
                self._emit_stream("stdout", f"[calfon] Saved C11 source to {target}\n")
            return {"status": "ok", "execution_count": self.execution_count, "payload": [], "user_expressions": {}}

        force_compile = False
        if first_line == "%%compile":
            force_compile = True
            code = "\n".join(stripped.splitlines()[1:])

        self._exec_seq += 1
        use_cc = force_compile or (not self.repl_ready) or bool(MAIN_DEF_RE.search(code))

        if use_cc:
            ok, stdout, stderr = self._compile_and_run_cc(code, standalone=force_compile)
        else:
            ok, stdout, stderr = self.repl.run_code(code, marker_id=self._exec_seq)

        if not silent:
            self._process_output(stdout, stderr)

        if not ok:
            return {
                "status": "error",
                "execution_count": self.execution_count,
                "ename": "CalfonExecutionError",
                "evalue": stderr.strip().splitlines()[-1] if stderr.strip() else "Execution failed",
                "traceback": stderr.splitlines(),
            }

        return {
            "status": "ok",
            "execution_count": self.execution_count,
            "payload": [],
            "user_expressions": {},
        }

    def do_shutdown(self, restart: bool):
        self.repl.stop()
        return {"status": "ok", "restart": restart}


if __name__ == "__main__":
    from ipykernel.kernelapp import IPKernelApp

    IPKernelApp.launch_instance(kernel_class=CalfonKernel)
