<#
.SYNOPSIS
    Build crunch, crater, and cyplot natively on Windows as optimized C11 shared libraries.
#>
param(
    [switch]$CyplotOnly
)

$ErrorActionPreference = "Stop"
$RootDir    = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$CalfonDir  = Join-Path $RootDir ".calfon"
$SrcDir     = Join-Path $CalfonDir "src"
$BuildDir   = Join-Path $CalfonDir "build"
$InstallDir = $CalfonDir

New-Item -ItemType Directory -Force -Path $SrcDir, $BuildDir, (Join-Path $InstallDir "include"), (Join-Path $InstallDir "lib"), (Join-Path $InstallDir "bin") | Out-Null

# Pick generator (prefer Ninja, then MinGW Makefiles)
$cmakeGen = @()
if (Get-Command ninja -ErrorAction SilentlyContinue) {
    $cmakeGen = @("-G", "Ninja")
} elseif (Get-Command mingw32-make -ErrorAction SilentlyContinue) {
    $cmakeGen = @("-G", "MinGW Makefiles")
}

# Ensure pkg-config and CMake find conda/pixi Windows Library/ prefix
if ($env:CONDA_PREFIX) {
    $condaLib = Join-Path $env:CONDA_PREFIX "Library"
    $pc1 = Join-Path $condaLib "lib\pkgconfig"
    $pc2 = Join-Path $condaLib "share\pkgconfig"
    $shimPcDir = Join-Path $InstallDir "pkgconfig"
    New-Item -ItemType Directory -Force -Path $shimPcDir | Out-Null
    # conda-forge expat on Windows ships expat.lib + expat.h without expat.pc
    if (-not (Test-Path (Join-Path $pc1 "expat.pc")) -and (Test-Path (Join-Path $condaLib "include\expat.h"))) {
        $prefixFwd = $condaLib -replace '\\', '/'
        @"
prefix=$prefixFwd
exec_prefix=`${prefix}
libdir=`${prefix}/lib
includedir=`${prefix}/include

Name: expat
Description: expat XML parser
Version: 2.6.0
Libs: -L`${libdir} -lexpat
Cflags: -I`${includedir}
"@ | Set-Content -Path (Join-Path $shimPcDir "expat.pc") -Encoding ASCII
    }
    $env:PKG_CONFIG_PATH = "$shimPcDir;$pc1;$pc2;$($env:PKG_CONFIG_PATH)"
    $env:CMAKE_PREFIX_PATH = "$condaLib;$($env:CMAKE_PREFIX_PATH)"
}

function Ensure-Repo([string]$Name, [string]$Url) {
    $dest = Join-Path $SrcDir $Name
    if (-not (Test-Path (Join-Path $dest ".git"))) {
        Write-Host "[calfon] Cloning $Name from $Url..." -ForegroundColor Cyan
        & git clone --depth 1 $Url $dest
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } else {
        Write-Host "[calfon] Using existing $Name checkout in $dest"
    }
}

# Prefer MinGW gcc if available on PATH (matches crater/crunch C11 GCC/Clang flags cleanly)
$ccArgs = @()
$gccCmd = Get-Command gcc -ErrorAction SilentlyContinue
if ($gccCmd) {
    $ccArgs = @("-DCMAKE_C_COMPILER=$($gccCmd.Source -replace '\\','/')")
}

# ---------------------------------------------------------------------------
# 1. Build cyplot (shared libcyplot.dll)
# ---------------------------------------------------------------------------
Ensure-Repo "cyplot" "https://github.com/mancap314/cyplot.git"
Write-Host "[calfon] Building cyplot natively on Windows..." -ForegroundColor Cyan
$cyBuild = Join-Path $BuildDir "cyplot"
if (Test-Path $cyBuild) { Remove-Item -Recurse -Force $cyBuild }

& cmake -S (Join-Path $SrcDir "cyplot") -B $cyBuild @cmakeGen @ccArgs `
    -DCMAKE_BUILD_TYPE=Release `
    -DBUILD_SHARED_LIBS=ON `
    -DCYPLOT_BUILD_TESTS=OFF `
    -DCYPLOT_BUILD_TOOLS=OFF `
    -DCYPLOT_BUILD_EXAMPLES=OFF `
    -DCYPLOT_INSTALL=ON `
    -DCMAKE_INSTALL_PREFIX="$InstallDir" `
    -DCMAKE_INSTALL_LIBDIR=lib
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& cmake --build $cyBuild --config Release -j
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& cmake --install $cyBuild --config Release
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($CyplotOnly) {
    Write-Host "[calfon] cyplot installed into $InstallDir" -ForegroundColor Green
    exit 0
}

# ---------------------------------------------------------------------------
# 2. Build crater (shared libcrater.dll)
# ---------------------------------------------------------------------------
Ensure-Repo "crater" "https://github.com/mancap314/crater.git"
Write-Host "[calfon] Building crater natively on Windows (-O3 -march=native)..." -ForegroundColor Cyan
$crBuild = Join-Path $BuildDir "crater"
if (Test-Path $crBuild) { Remove-Item -Recurse -Force $crBuild }

& cmake -S (Join-Path $SrcDir "crater") -B $crBuild @cmakeGen @ccArgs `
    -DCMAKE_BUILD_TYPE=Release `
    -DBUILD_SHARED_LIBS=ON `
    -DCRATER_ENABLE_NATIVE_SIMD=ON `
    -DCRATER_BUILD_TESTS=OFF `
    -DCRATER_BUILD_BENCHES=OFF `
    -DCRATER_BUILD_EXAMPLES=OFF `
    -DCMAKE_INSTALL_PREFIX="$InstallDir" `
    -DCMAKE_INSTALL_LIBDIR=lib
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& cmake --build $crBuild --config Release -j
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& cmake --install $crBuild --config Release
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# ---------------------------------------------------------------------------
# 3. Build crunch (static PIC -> shared libcrunch.dll + libcrunch.a)
# ---------------------------------------------------------------------------
Ensure-Repo "crunch" "https://github.com/mancap314/crunch.git"
Write-Host "[calfon] Building crunch natively on Windows (-O3 -march=native)..." -ForegroundColor Cyan
$cnBuild = Join-Path $BuildDir "crunch"
if (Test-Path $cnBuild) { Remove-Item -Recurse -Force $cnBuild }

& cmake -S (Join-Path $SrcDir "crunch") -B $cnBuild @cmakeGen @ccArgs `
    -DCMAKE_BUILD_TYPE=Release `
    -DCMAKE_POSITION_INDEPENDENT_CODE=ON `
    -DCRUNCH_ENABLE_NATIVE_SIMD=ON `
    -DCRUNCH_BUILD_TESTS=OFF `
    -DCRUNCH_BUILD_BENCHES=OFF `
    -DCRUNCH_BUILD_EXAMPLES=OFF
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& cmake --build $cnBuild --config Release -j
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Copy-Item -Force (Join-Path $cnBuild "libcrunch.a") (Join-Path $InstallDir "lib\libcrunch.a")
Copy-Item -Recurse -Force (Join-Path $SrcDir "crunch\include\crunch") (Join-Path $InstallDir "include\")

# Also package libcrunch.dll + import lib so clang-repl can load it dynamically
$ccExe = if ($gccCmd) { $gccCmd.Source } else { (Get-Command clang).Source }
$condaLibDir = Join-Path $env:CONDA_PREFIX "Library\lib"
& $ccExe -shared `
    "-Wl,--whole-archive" (Join-Path $cnBuild "libcrunch.a") "-Wl,--no-whole-archive" `
    "-Wl,--out-implib,$(Join-Path $InstallDir 'lib\libcrunch.dll.a')" `
    "-L$condaLibDir" -lsqlite3 -lzstd -lz -lexpat -lminizip -lpthread -lm `
    -o (Join-Path $InstallDir "bin\libcrunch.dll")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "[calfon] Built and installed all three libraries natively on Windows:" -ForegroundColor Green
Get-ChildItem (Join-Path $InstallDir "bin\*.dll") | Format-Table Name, Length -AutoSize
