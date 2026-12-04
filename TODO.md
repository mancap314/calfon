# Calfon Implementation TODO

## Phase 0: Repository & API Inspection
- [x] Clone `mancap314/crunch`, `mancap314/crater`, and `mancap314/cyplot` into `.calfon/src/`
- [x] Inspect build systems, dependencies, and public C headers of all three libraries
- [x] Verify C11 vs. `xeus-cpp` header compatibility and note any required wrappers/shims

## Phase 1: Cross-Platform Environment & Build Automation
- [x] Add `.gitignore` for `.calfon/`, `.pixi/`, build artifacts, and Jupyter checkpoints
- [x] Create `pixi.toml` with `jupyterlab`, `xeus-cpp`, compiler/build toolchain, and cross-platform tasks (`setup-libs`, `lab`, `verify`)
- [x] Create `scripts/build_libs.sh` (Linux & macOS) to clone/update and compile `crunch`, `crater`, and `cyplot` with `-O3` optimizations
- [x] Create `scripts/build_libs.ps1` (Windows) to clone/update and compile `crunch`, `crater`, and `cyplot` with `-O3` optimizations
- [x] Create `scripts/setup.sh` (Linux & macOS) for one-command environment bootstrap
- [x] Create `scripts/setup.ps1` (Windows) for one-command environment bootstrap

## Phase 2: Calfon Notebook Prelude
- [x] Create `include/calfon_notebook.h` to load `crunch`, `crater`, and `cyplot` in one `#include`
- [x] Add inline display helpers (`calfon_show_svg`, `calfon_show_png`, `calfon_show_html`, DataFrame rendering) and benchmark macros (`CALFON_BENCH_START` / `CALFON_BENCH_END`)

## Phase 3: Curated Jupyter Notebooks
- [x] Create `notebooks/01_getting_started.ipynb` (5-minute tour of `crunch`, `cyplot`, and `crater`)
- [x] Create `notebooks/02_data_wrangling_crunch.ipynb` (chaining, filtering, aggregations, missing data, benchmarks)
- [x] Create `notebooks/03_scientific_plotting_cyplot.ipynb` (plot gallery, styling, inline rendering)
- [x] Create `notebooks/04_end_to_end_ml_workflow.ipynb` (full ML pipeline combining `crunch`, `crater`, and `cyplot`)

## Phase 4: Documentation
- [x] Write `HOWTO.md` with step-by-step setup (automated + manual) for Linux, macOS, and Windows, notebook usage, performance tuning, and troubleshooting

## Phase 5: Verification & Quality Checks
- [x] Verify `include/calfon_notebook.h` and all four notebooks' C11 code compile cleanly (`gcc -std=c11 -Wall -Wextra -fsyntax-only` — 0 errors, 0 warnings)
- [x] Validate PowerShell scripts (`setup.ps1`, `build_libs.ps1`) and verify native Windows `cyplot` build (`.\scripts\build_libs.ps1 -CyplotOnly` → `libcyplot.dll` installed)
- [x] Review Linux/macOS shell scripts (`setup.sh`, `build_libs.sh`) for POSIX/bash portability
- [x] Run full stack build (`libcrunch.dll`, `libcrater.dll`, `libcyplot.dll`) & execute `notebooks/01_getting_started.ipynb` end-to-end via Jupyter (`pixi run jupyter nbconvert --execute`) natively on Windows — 0 errors, inline HTML table & PNG plot verified!
