#!/usr/bin/env bash
# Build crunch, crater, and cyplot as optimized C11 shared libraries into .calfon/
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
CALFON_DIR="${ROOT_DIR}/.calfon"
SRC_DIR="${CALFON_DIR}/src"
BUILD_DIR="${CALFON_DIR}/build"
INSTALL_DIR="${CALFON_DIR}"

mkdir -p "${SRC_DIR}" "${BUILD_DIR}" "${INSTALL_DIR}/include" "${INSTALL_DIR}/lib"

OS_NAME="$(uname -s)"
if [[ "${OS_NAME}" == "Darwin" ]]; then
    SHLIB_EXT="dylib"
    JOBS="$(sysctl -n hw.ncpu)"
else
    SHLIB_EXT="so"
    JOBS="$(nproc 2>/dev/null || echo 4)"
fi

# Ensure pkg-config finds conda/pixi libraries first
if [[ -n "${CONDA_PREFIX:-}" ]]; then
    export PKG_CONFIG_PATH="${CONDA_PREFIX}/lib/pkgconfig:${CONDA_PREFIX}/share/pkgconfig:${PKG_CONFIG_PATH:-}"
    export CMAKE_PREFIX_PATH="${CONDA_PREFIX}:${CMAKE_PREFIX_PATH:-}"
fi

clone_or_update() {
    local name="$1"
    local url="$2"
    local dest="${SRC_DIR}/${name}"
    if [[ ! -d "${dest}/.git" ]]; then
        echo "[calfon] Cloning ${name} from ${url}..."
        git clone --depth 1 "${url}" "${dest}"
    else
        echo "[calfon] Using existing ${name} checkout in ${dest}"
    fi
}

clone_or_update "crunch" "https://github.com/mancap314/crunch.git"
clone_or_update "crater" "https://github.com/mancap314/crater.git"
clone_or_update "cyplot" "https://github.com/mancap314/cyplot.git"

# ---------------------------------------------------------------------------
# 1. Build crunch (static PIC -> shared libcrunch.{so,dylib})
# ---------------------------------------------------------------------------
echo "[calfon] Building crunch (-O3 -march=native)..."
cmake -S "${SRC_DIR}/crunch" -B "${BUILD_DIR}/crunch" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
    -DCRUNCH_ENABLE_NATIVE_SIMD=ON \
    -DCRUNCH_BUILD_TESTS=OFF \
    -DCRUNCH_BUILD_BENCHES=OFF \
    -DCRUNCH_BUILD_EXAMPLES=OFF
cmake --build "${BUILD_DIR}/crunch" -j "${JOBS}"

# Package libcrunch.a into a shared library so clang-repl and cells can dlopen it
CRUNCH_DEPS="$(pkg-config --libs sqlite3 libzstd zlib expat minizip)"
CC_BIN="${CC:-$(command -v clang || command -v gcc || command -v cc)}"
if [[ "${OS_NAME}" == "Darwin" ]]; then
    "${CC_BIN}" -dynamiclib \
        -Wl,-force_load,"${BUILD_DIR}/crunch/libcrunch.a" \
        ${CRUNCH_DEPS} -lpthread -lm \
        -install_name "@rpath/libcrunch.dylib" \
        -o "${INSTALL_DIR}/lib/libcrunch.dylib"
else
    "${CC_BIN}" -shared \
        -Wl,--whole-archive "${BUILD_DIR}/crunch/libcrunch.a" -Wl,--no-whole-archive \
        ${CRUNCH_DEPS} -lpthread -lm \
        -Wl,-soname,libcrunch.so \
        -o "${INSTALL_DIR}/lib/libcrunch.so"
fi
cp "${BUILD_DIR}/crunch/libcrunch.a" "${INSTALL_DIR}/lib/libcrunch.a"
cp -R "${SRC_DIR}/crunch/include/crunch" "${INSTALL_DIR}/include/"

# ---------------------------------------------------------------------------
# 2. Build crater (shared libcrater.{so,dylib})
# ---------------------------------------------------------------------------
echo "[calfon] Building crater (-O3 -march=native)..."
cmake -S "${SRC_DIR}/crater" -B "${BUILD_DIR}/crater" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=ON \
    -DCRATER_ENABLE_NATIVE_SIMD=ON \
    -DCRATER_BUILD_TESTS=OFF \
    -DCRATER_BUILD_BENCHES=OFF \
    -DCRATER_BUILD_EXAMPLES=OFF \
    -DCMAKE_INSTALL_PREFIX="${INSTALL_DIR}" \
    -DCMAKE_INSTALL_LIBDIR=lib
cmake --build "${BUILD_DIR}/crater" -j "${JOBS}"
cmake --install "${BUILD_DIR}/crater"

# ---------------------------------------------------------------------------
# 3. Build cyplot (shared libcyplot.{so,dylib})
# ---------------------------------------------------------------------------
echo "[calfon] Building cyplot (-O3)..."
cmake -S "${SRC_DIR}/cyplot" -B "${BUILD_DIR}/cyplot" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=ON \
    -DCYPLOT_BUILD_TESTS=OFF \
    -DCYPLOT_BUILD_TOOLS=OFF \
    -DCYPLOT_BUILD_EXAMPLES=OFF \
    -DCYPLOT_INSTALL=ON \
    -DCMAKE_INSTALL_PREFIX="${INSTALL_DIR}" \
    -DCMAKE_INSTALL_LIBDIR=lib
cmake --build "${BUILD_DIR}/cyplot" -j "${JOBS}"
cmake --install "${BUILD_DIR}/cyplot"

echo ""
echo "[calfon] Built and installed all libraries into ${INSTALL_DIR}:"
ls -lh "${INSTALL_DIR}/lib"/lib*.${SHLIB_EXT}* 2>/dev/null || ls -lh "${INSTALL_DIR}/lib"
