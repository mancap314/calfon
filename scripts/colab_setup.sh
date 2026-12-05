#!/usr/bin/env bash
# Fast Google Colab bootstrap for Calfon (crunch + crater + cyplot).
# Run in Cell 1 of any Google Colab notebook:
#   !curl -fsSL https://raw.githubusercontent.com/mancap314/calfon/main/scripts/colab_setup.sh | bash
#   %load_ext calfon_magic
set -euo pipefail

CALFON_DIR="${CALFON_ROOT:-/content/calfon}"

echo "============================================================"
echo "  Calfon Colab Setup — C11 ML Stack (crunch + crater + cyplot)"
echo "============================================================"

# 1. Install system build tools & C library dependencies via apt
echo "[calfon] Installing C11 build dependencies..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq \
    build-essential cmake ninja-build pkg-config git \
    libsqlite3-dev libzstd-dev zlib1g-dev libexpat1-dev libminizip-dev \
    >/dev/null

# Try to ensure clang-repl is available for fast persistent JIT (falls back cleanly to gcc if unavailable)
if ! command -v clang-repl >/dev/null 2>&1; then
    for ver in 19 18 17 16; do
        if command -v "clang-repl-${ver}" >/dev/null 2>&1; then
            ln -sf "$(command -v "clang-repl-${ver}")" /usr/local/bin/clang-repl
            break
        fi
    done
fi
if ! command -v clang-repl >/dev/null 2>&1; then
    echo "[calfon] Installing clang-tools for clang-repl C11 JIT..."
    apt-get install -y -qq clang-tools >/dev/null 2>&1 || true
    for ver in 19 18 17 16; do
        if command -v "clang-repl-${ver}" >/dev/null 2>&1; then
            ln -sf "$(command -v "clang-repl-${ver}")" /usr/local/bin/clang-repl
            break
        fi
    done
fi

# 2. Clone Calfon repository
if [[ ! -d "${CALFON_DIR}/.git" ]]; then
    echo "[calfon] Cloning mancap314/calfon into ${CALFON_DIR}..."
    git clone --depth 1 https://github.com/mancap314/calfon.git "${CALFON_DIR}"
fi

# 3. Build crunch, crater, and cyplot (-O3 -march=native)
chmod +x "${CALFON_DIR}/scripts/build_libs.sh"
bash "${CALFON_DIR}/scripts/build_libs.sh"

# 4. Register kernel/ on Python's import path so `%load_ext calfon_magic` works immediately
SITE_DIR="$(python3 -c 'import site; print(site.getsitepackages()[0])')"
echo "${CALFON_DIR}/kernel" > "${SITE_DIR}/calfon.pth"

echo ""
echo "============================================================"
echo "  Calfon is ready in Google Colab!"
echo "  Run:  %load_ext calfon_magic"
echo "  Then start any cell with %%calfon"
echo "============================================================"
