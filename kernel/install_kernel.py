#!/usr/bin/env python3
"""Install the Calfon C11 Jupyter kernelspec into the active Python/Jupyter prefix."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from jupyter_client.kernelspec import KernelSpecManager


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    kernel_script = repo_root / "kernel" / "calfon_kernel.py"

    spec = {
        "argv": [
            sys.executable,
            str(kernel_script),
            "-f",
            "{connection_file}",
        ],
        "display_name": "Calfon (C11)",
        "language": "c",
        "env": {
            "CALFON_ROOT": str(repo_root),
        },
        "metadata": {
            "debugger": False,
        },
    }

    with tempfile.TemporaryDirectory(prefix="calfon_kspec_") as tmpdir:
        spec_dir = Path(tmpdir)
        (spec_dir / "kernel.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")

        ksm = KernelSpecManager()
        prefix = sys.prefix
        dest = ksm.install_kernel_spec(str(spec_dir), kernel_name="calfon_c", user=False, prefix=prefix)
        print(f"[calfon] Installed Jupyter kernel 'calfon_c' ('Calfon (C11)') at: {dest}")


if __name__ == "__main__":
    main()
