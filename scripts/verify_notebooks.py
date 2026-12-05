#!/usr/bin/env python3
"""Headlessly execute all Calfon Jupyter notebooks and verify zero errors."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    nb_dir = repo_root / "notebooks"
    notebooks = [nb for nb in sorted(nb_dir.glob("*.ipynb")) if not nb.name.startswith("colab_")]
    if not notebooks:
        print("[calfon] No notebooks found in notebooks/", file=sys.stderr)
        return 1

    failures = 0
    with tempfile.TemporaryDirectory(prefix="calfon_nb_verify_") as out_dir:
        for nb in notebooks:
            print(f"[calfon] Executing {nb.name} ...")
            cmd = [
                sys.executable,
                "-m",
                "nbconvert",
                "--to",
                "notebook",
                "--execute",
                "--ExecutePreprocessor.timeout=180",
                "--output-dir",
                out_dir,
                str(nb),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                failures += 1
                print(f"[calfon] FAILED: {nb.name}", file=sys.stderr)
                print(proc.stderr, file=sys.stderr)
            else:
                print(f"[calfon] OK: {nb.name}")

    if failures:
        print(f"[calfon] {failures}/{len(notebooks)} notebook(s) failed.", file=sys.stderr)
        return 1

    print(f"[calfon] All {len(notebooks)} notebooks executed cleanly!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
