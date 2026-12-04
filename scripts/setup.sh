#!/usr/bin/env bash
# One-command Calfon environment setup for Linux and macOS.
# Installs pixi (if missing), provisions JupyterLab + Clang C11 + dependencies,
# builds crunch + crater + cyplot, and registers the 'Calfon (C11)' Jupyter kernel.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

echo "============================================================"
echo "  Calfon Setup — C11 Machine Learning Notebook Suite"
echo "  Stack: crunch + crater + cyplot"
echo "============================================================"

# 1. Install pixi if not already available
if ! command -v pixi >/dev/null 2>&1; then
    echo "[calfon] Installing pixi (fast cross-platform package manager)..."
    curl -fsSL https://pixi.sh/install.sh | bash
    export PATH="${HOME}/.pixi/bin:${PATH}"
fi

if ! command -v pixi >/dev/null 2>&1; then
    echo "[calfon] ERROR: pixi was installed but is not on PATH. Add ~/.pixi/bin to PATH and re-run." >&2
    exit 1
fi

echo "[calfon] Using pixi: $(pixi --version)"

# 2. Resolve and install the isolated conda-forge environment
echo "[calfon] Installing JupyterLab, LLVM/clang-repl, CMake, Ninja, and C libraries..."
pixi install

# 3. Build crunch, crater, and cyplot + register the Calfon (C11) kernel
echo "[calfon] Building crunch, crater, and cyplot and registering the C11 kernel..."
pixi run setup-all

echo ""
echo "============================================================"
echo "  Calfon is ready!"
echo "  Launch JupyterLab with:"
echo "      pixi run lab"
echo ""
echo "  Verify all notebooks headlessly with:"
echo "      pixi run verify"
echo "============================================================"
