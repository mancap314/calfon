#!/usr/bin/env python3
"""
IPython / Google Colab magic extension for Calfon (C11).

Usage in Google Colab or any Python Jupyter notebook:
    %load_ext calfon_magic

    %%calfon
    #include "calfon_notebook.h"
    printf("Hello from C11!\\n");

Options:
    %calfon_mode on         Treat all subsequent cells as C11 (no %%calfon needed!)
    %calfon_mode off        Return to normal Python mode
    %%py                    Run a Python cell while %calfon_mode on is active
    %%calfon                Run a single cell in persistent clang-repl C11 JIT
    %%calfon --compile      Compile & run as a standalone -O2 C11 binary
    %%calfon --save out.c   Save cell source to out.c
    %calfon_reset           Reset the live C11 JIT session
"""

from __future__ import annotations

import os
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

from IPython.core.magic import Magics, cell_magic, line_magic, magics_class
from IPython.display import HTML, Image, SVG, display

# Reuse the core C11 engine from kernel/calfon_kernel.py
_KERNEL_DIR = Path(__file__).resolve().parent
if str(_KERNEL_DIR) not in sys.path:
    sys.path.insert(0, str(_KERNEL_DIR))

from calfon_kernel import (  # noqa: E402
    MAIN_DEF_RE,
    MIME_MARKER_RE,
    ClangReplSession,
    _find_shared_lib,
    _repo_root,
)


@magics_class
class CalfonMagics(Magics):
    """IPython cell/line magics powering %%calfon in Google Colab & Jupyter."""

    def __init__(self, shell):
        super().__init__(shell)
        self.repo_root = _repo_root()
        self.repl = ClangReplSession(self.repo_root)
        self.repl_ready = False
        self._exec_seq = 0
        self._cc_headers: List[str] = []
        self._cc_history: List[str] = []
        self._calfon_mode = False
        self._transformer = self._transform_lines
        self._ensure_started()

    def _transform_lines(self, lines: List[str]) -> List[str]:
        """When %calfon_mode on is active, treat non-magic cells as %%calfon C11."""
        if not self._calfon_mode or not lines:
            return lines
        first_non_empty = ""
        for ln in lines:
            s = ln.strip()
            if s:
                first_non_empty = s
                break
        if not first_non_empty:
            return lines
        # Let line/cell magics (%, %%) and shell escapes (!) pass through untouched
        if first_non_empty.startswith(("%", "!")):
            return lines
        return ["%%calfon\n"] + lines

    def _ensure_started(self) -> None:
        engine_pref = os.environ.get("CALFON_KERNEL_ENGINE", "auto").lower()
        if engine_pref in ("auto", "clang-repl") and not self.repl_ready:
            ok, msg = self.repl.start()
            self.repl_ready = ok
            if ok:
                print(f"[calfon] {msg}")
            else:
                print(f"[calfon] clang-repl unavailable ({msg}); using native C11 compiler backend.")

    def _render_output(self, stdout: str, stderr: str) -> None:
        clean_lines: List[str] = []
        for line in stdout.splitlines(keepends=True):
            m = MIME_MARKER_RE.search(line)
            if m:
                mime_type = m.group(1).strip()
                file_path = Path(m.group(2).strip())
                self._display_file(mime_type, file_path)
                remainder = MIME_MARKER_RE.sub("", line)
                if remainder.strip():
                    clean_lines.append(remainder)
            else:
                clean_lines.append(line)

        clean_stdout = "".join(clean_lines)
        if clean_stdout:
            print(clean_stdout, end="")
        if stderr:
            print(stderr, file=sys.stderr, end="")

    def _display_file(self, mime_type: str, file_path: Path) -> None:
        if not file_path.exists():
            print(f"[calfon] Display file not found: {file_path}", file=sys.stderr)
            return
        try:
            if mime_type == "image/png":
                display(Image(data=file_path.read_bytes(), format="png"))
            elif mime_type == "image/svg+xml":
                display(SVG(data=file_path.read_text(encoding="utf-8", errors="replace")))
            elif mime_type == "text/html":
                display(HTML(file_path.read_text(encoding="utf-8", errors="replace")))
            else:
                print(file_path.read_text(encoding="utf-8", errors="replace"))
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
            return False, "", "No C11 compiler (gcc, clang, cc) found in PATH.\n"

        inc_root = self.repo_root / "include"
        inc_calfon = self.repo_root / ".calfon" / "include"
        lib_dir = self.repo_root / ".calfon" / "lib"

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
            start_marker = "__CALFON_CELL_START__"
            parts: List[str] = list(all_headers)
            parts.append("#include <stdio.h>")
            parts.append("int main(void) {")
            for prev in self._cc_history:
                parts.append(prev)
            parts.append(f'    fflush(stdout); printf("\\n{start_marker}\\n"); fflush(stdout);')
            parts.extend(cell_body)
            parts.append("    fflush(stdout); fflush(stderr);")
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
                "-o",
                str(bin_path),
                f"-L{lib_dir}",
            ]
            if "clang" in Path(compiler).name.lower():
                cmd.append("-Wno-dollar-in-identifier-extension")
            if platform.system() != "Windows":
                cmd.append(f"-Wl,-rpath,{lib_dir}")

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

    @line_magic
    def calfon_mode(self, line: str = "") -> None:
        """Toggle automatic C11 mode: `%calfon_mode on` or `%calfon_mode off`."""
        arg = line.strip().lower()
        if arg in ("", "on", "1", "true"):
            self._calfon_mode = True
            if self._transformer not in self.shell.input_transformers_cleanup:
                self.shell.input_transformers_cleanup.insert(0, self._transformer)
            print("[calfon] C11 mode ON — write pure C11 cells directly (use %%py for Python cells, or %calfon_mode off).")
        elif arg in ("off", "0", "false"):
            self._calfon_mode = False
            if self._transformer in self.shell.input_transformers_cleanup:
                self.shell.input_transformers_cleanup.remove(self._transformer)
            print("[calfon] C11 mode OFF — back to Python cells (use %%calfon for C11 cells).")
        else:
            print("[calfon] Usage: %calfon_mode on | off", file=sys.stderr)

    @cell_magic
    def py(self, line: str, cell: str) -> None:
        """Execute a Python cell in the live notebook namespace while %calfon_mode on is active."""
        prev = self._calfon_mode
        self._calfon_mode = False
        try:
            self.shell.run_cell(cell)
        finally:
            self._calfon_mode = prev

    @line_magic
    def calfon_reset(self, line: str = "") -> None:
        """Reset the live Calfon C11 JIT session."""
        self._cc_headers.clear()
        self._cc_history.clear()
        ok, msg = self.repl.start()
        self.repl_ready = ok
        print(f"[calfon] Session reset: {msg}")

    @cell_magic
    def calfon(self, line: str, cell: str) -> None:
        """Execute a C11 cell using the Calfon stack (crunch + crater + cyplot)."""
        args = shlex.split(line)
        if "--save" in args:
            idx = args.index("--save")
            if idx + 1 >= len(args):
                print("[calfon] Usage: %%calfon --save path/to/file.c", file=sys.stderr)
                return
            target = Path(args[idx + 1])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(cell.rstrip() + "\n", encoding="utf-8")
            print(f"[calfon] Saved C11 source to {target}")
            return

        force_compile = "--compile" in args
        self._exec_seq += 1
        use_cc = force_compile or (not self.repl_ready) or bool(MAIN_DEF_RE.search(cell))

        if use_cc:
            ok, stdout, stderr = self._compile_and_run_cc(cell, standalone=force_compile)
        else:
            ok, stdout, stderr = self.repl.run_code(cell, marker_id=self._exec_seq)

        self._render_output(stdout, stderr)
        if not ok:
            raise RuntimeError("Calfon C11 cell execution failed (see stderr above).")


def load_ipython_extension(ipython) -> None:
    ipython.register_magics(CalfonMagics(ipython))
