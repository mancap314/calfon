<#
.SYNOPSIS
    One-command native Windows setup for Calfon (crunch + crater + cyplot).
#>
$ErrorActionPreference = "Stop"
$RootDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $RootDir

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  Calfon Setup for Windows (100% Native)" -ForegroundColor Cyan
Write-Host "  Stack: crunch + crater + cyplot" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Install pixi natively on Windows if missing
if (-not (Get-Command pixi -ErrorAction SilentlyContinue)) {
    Write-Host "[calfon] Installing pixi..." -ForegroundColor Cyan
    Invoke-RestMethod -Uri "https://pixi.sh/install.ps1" | Invoke-Expression
    $pixiBin = Join-Path $env:USERPROFILE ".pixi\bin"
    if (Test-Path $pixiBin) {
        $env:PATH = "$pixiBin;$($env:PATH)"
    }
}

if (-not (Get-Command pixi -ErrorAction SilentlyContinue)) {
    Write-Error "pixi was installed but is not on PATH. Open a new terminal or add $env:USERPROFILE\.pixi\bin to PATH, then re-run."
}

Write-Host "[calfon] Using $(& pixi --version)"

# 2. Provision JupyterLab, LLVM/clang-repl, CMake, Ninja, and C deps
Write-Host "[calfon] Installing JupyterLab, LLVM/clang-repl, and C libraries via pixi..." -ForegroundColor Cyan
& pixi install
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 3. Build crunch, crater, cyplot + register the Calfon (C11) kernel
Write-Host "[calfon] Building crunch, crater, cyplot and registering the C11 kernel..." -ForegroundColor Cyan
& pixi run setup-all
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host "  Calfon is ready on Windows!" -ForegroundColor Green
Write-Host "  Launch JupyterLab with:" -ForegroundColor White
Write-Host "      pixi run lab" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Verify all notebooks headlessly with:" -ForegroundColor White
Write-Host "      pixi run verify" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Green
