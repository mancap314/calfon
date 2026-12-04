# Implementation Plan: Calfon (C Machine Learning Notebook Suite)

This plan outlines how to build an ergonomic, high-performance interactive notebook environment for the C machine learning stack described in [PHILOSOPHY.md](PHILOSOPHY.md):

1. **[crunch](https://github.com/mancap314/crunch)** — DataFrame manipulation, data processing, and transformation
2. **[crater](https://github.com/mancap314/crater)** — Classical machine learning modeling (C11, SIMD/AVX2, optional OpenBLAS, zero-copy `crunch` bridge)
3. **[cyplot](https://github.com/mancap314/cyplot)** — Scientific plotting

Every design decision prioritizes the two core principles from `PHILOSOPHY.md`:
- **Performance**: Native compiled `-O3` shared libraries, zero-copy data handoff, LLVM ORC JIT cell execution, and minimal resource footprint.
- **Ease of use**: Single-command cross-platform setup, single-line notebook initialization, inline plot/table rendering, clear chaining-style examples, and beginner-friendly documentation.

---

## 1. Architecture & Technical Choices

### 1.1 Interactive C Interpreter (Jupyter Kernel)
To provide true notebook interactivity (persistent variables and state across cells, fast incremental execution, and inline rich outputs like PNG/SVG plots) across **Linux, macOS, and Windows**:

- **Primary Kernel: `xeus-cpp` (LLVM `clang-repl` / `CppInterOp`)**
  - **Why**: Native pre-built packages on `conda-forge` for `linux-64`, `osx-64`, `osx-arm64`, and `win-64`. Executes code via LLVM's ORC JIT (near-native speed, persistent state across cells) and supports Jupyter's rich MIME display protocol (`image/png`, `image/svg+xml`, `text/html`) for rendering `cyplot` figures and `crunch` tables inline.
  - **C11 Compatibility Strategy**:
    - `crunch`, `crater`, and `cyplot` are compiled as native C11 shared libraries (`libcrunch`, `libcrater`, `libcyplot`) with full optimization (`-O3`, AVX2/FMA where available).
    - A lightweight **Calfon Notebook Prelude** (`include/calfon_notebook.h`) wraps library headers with `extern "C"` guards, loads the shared libraries via `#pragma cling load(...)`, and exposes thin inline-display helpers (`calfon_show_svg`, `calfon_show_png`, `calfon_show_html`).
    - If any library header uses C11-only syntax incompatible with C++ parsing (e.g., `_Generic`, C99/C11 compound literals, `restrict`), we will either provide clean C/C++-compatible shim macros in `calfon_notebook.h` or verify `clang-repl`'s C mode so notebook cells remain idiomatic, clean, and boilerplate-free.

### 1.2 Environment & Dependency Management
- **Primary Manager: `pixi` (conda-forge)**
  - Single standalone binary, lockfile-backed, fast parallel downloads, and identical workflow on **Linux, macOS (Intel & Apple Silicon), and Windows**.
  - `pixi.toml` pins `jupyterlab`, `xeus-cpp`, C compiler toolchain, `cmake`, `git`, and optional `openblas`.
  - Exposes simple cross-platform tasks:
    - `pixi run setup-libs` — clone/update and build `crunch`, `crater`, and `cyplot`
    - `pixi run lab` — launch JupyterLab preconfigured with Calfon include/library paths
    - `pixi run verify` — run smoke tests and execute notebooks headlessly to validate outputs

### 1.3 Proposed Repository Layout
```text
calfon/
├── PHILOSOPHY.md
├── PLAN.md
├── HOWTO.md                         # Step-by-step setup & usage guide
├── pixi.toml                        # Cross-platform environment & tasks
├── include/
│   └── calfon_notebook.h            # 1-line prelude: loads libs + inline display helpers
├── scripts/
│   ├── setup.sh                     # Automated setup for Linux & macOS
│   ├── setup.ps1                    # Automated setup for Windows (PowerShell)
│   ├── build_libs.sh                # Clone & compile crunch, crater, cyplot (Unix)
│   └── build_libs.ps1               # Clone & compile crunch, crater, cyplot (Windows)
├── data/
│   └── (small sample CSVs / generators for self-contained notebooks)
├── notebooks/
│   ├── 01_getting_started.ipynb
│   ├── 02_data_wrangling_crunch.ipynb
│   ├── 03_scientific_plotting_cyplot.ipynb
│   └── 04_end_to_end_ml_workflow.ipynb
└── .calfon/                         # (gitignored) cloned repos, build artifacts, lib/, include/
```

---

## 2. Step-by-Step Implementation Phases

### Phase 0: Repository & API Inspection
Before writing code, inspect the three upstream libraries so every build command and notebook cell uses their exact, verified public APIs:
1. Clone `mancap314/crunch`, `mancap314/crater`, and `mancap314/cyplot` into `.calfon/src/` (or reference local checkouts if available).
2. Inspect each repo's build system (`CMakeLists.txt`, `Makefile`, or single-header), dependencies (e.g., OpenBLAS, libpng/cairo/SVG output), and public headers.
3. Check C11 vs. C++ header compatibility with `xeus-cpp` and note any required `extern "C"` or macro shims.

### Phase 1: Cross-Platform Environment & Build Automation
1. Create `pixi.toml` targeting `linux-64`, `osx-64`, `osx-arm64`, and `win-64` with `jupyterlab`, `xeus-cpp`, build tools, and task definitions.
2. Create `scripts/build_libs.sh` (Linux/macOS) and `scripts/build_libs.ps1` (Windows):
   - Clone or pull `crunch`, `crater`, and `cyplot` into `.calfon/src/`.
   - Build optimized shared libraries (`-O3`, native SIMD flags where supported, OpenBLAS if available) and install headers + binaries into `.calfon/include/` and `.calfon/lib/`.
3. Create `scripts/setup.sh` (Linux/macOS) and `scripts/setup.ps1` (Windows):
   - Install `pixi` automatically if not already present.
   - Run `pixi install` to provision JupyterLab + `xeus-cpp` + toolchain.
   - Invoke the library build script.
   - Verify the installation with a quick smoke test and print the single command (`pixi run lab`) to start JupyterLab.
4. Add `.gitignore` to keep `.calfon/`, `.pixi/`, and Jupyter checkpoints out of version control.

### Phase 2: Calfon Notebook Prelude (`include/calfon_notebook.h`)
Create a single header so every notebook begins cleanly with:
```c
#include "calfon_notebook.h"
```
This header will:
- Register `.calfon/include` and `.calfon/lib` paths and load `libcrunch`, `libcrater`, and `libcyplot` via `#pragma cling`.
- Include the public headers of all three libraries safely.
- Provide ergonomic inline rendering helpers using `xeus-cpp`'s MIME display API:
  - Inline SVG/PNG rendering for `cyplot` plots directly under notebook cells.
  - Clean formatted table/HTML output for `crunch` DataFrames.
  - Simple timing/memory helper macros (`CALFON_BENCH_START` / `CALFON_BENCH_END`) to highlight performance directly in notebooks.

### Phase 3: Curated Jupyter Notebooks
Design four progressive, self-contained notebooks emphasizing clarity, chaining ergonomics, and measurable performance:

1. **`notebooks/01_getting_started.ipynb` — Calfon Quickstart**
   - 5-minute tour of the full stack.
   - Load or generate a small dataset with `crunch`, run a chained filter/transform, plot with `cyplot` inline, train & predict with `crater`, and print execution time.
2. **`notebooks/02_data_wrangling_crunch.ipynb` — Data Processing with `crunch`**
   - CSV I/O, inspecting schemas and summaries, chaining filters/projections/derived columns, grouping & aggregation, missing-value handling, and memory/speed benchmarks.
3. **`notebooks/03_scientific_plotting_cyplot.ipynb` — Scientific Visualization with `cyplot`**
   - Gallery of plot types supported by `cyplot` (e.g., scatter, line, histogram, heatmaps/subplots), styling and annotations, and inline rendering in Jupyter.
4. **`notebooks/04_end_to_end_ml_workflow.ipynb` — End-to-End ML Pipeline**
   - Complete practical ML case study combining all three libraries:
     - Exploratory analysis (`crunch` + `cyplot`)
     - Feature engineering & train/test split (`crunch`)
     - Zero-copy handoff to `crater`, model training & comparison across multiple algorithms
     - Evaluation metrics and diagnostic plots (residuals, decision boundary / ROC / confusion matrix via `cyplot`)
     - End-to-end runtime and memory footprint summary.

### Phase 4: Documentation (`HOWTO.md`)
Write a clear, step-by-step `HOWTO.md` tailored for both beginners and experienced developers:
- **Quick Start (1-command setup)** for Linux, macOS, and Windows.
- **Manual Setup** walkthrough (explaining what each step does under the hood).
- **Launching & Using Notebooks** (starting JupyterLab, choosing the C/C++ kernel, running cells, inline plots).
- **Performance Tuning** (SIMD/AVX2 flags, OpenBLAS backend, memory management in interactive sessions).
- **Troubleshooting** (redefinition errors / restarting the kernel, platform-specific compiler notes, updating the three libraries).

### Phase 5: Verification & Quality Checks
1. Run the Windows setup script (`scripts/setup.ps1`) locally to verify end-to-end installation and library compilation.
2. Execute all four notebooks non-interactively (`jupyter nbconvert --to notebook --execute`) to confirm zero compilation/runtime errors and verify that inline outputs (tables, metrics, plots) render properly.
3. Review Linux/macOS shell scripts (`setup.sh`, `build_libs.sh`) for POSIX/bash correctness and portability.

---

## 3. Risks & Open Questions to Confirm Before Coding

1. **Project Naming**: The workspace directory is `calfon` while the prompt refers to `falcon`. Confirm whether documentation, headers, and directories should use **Falcon** (`falcon_notebook.h`, `.falcon/`) or **Calfon**.
2. **Upstream Repo Access**: `crunch`, `crater`, and `cyplot` will need to be cloned from GitHub (`https://github.com/mancap314/...`) during Phase 0, or pointed to local directories if they are already checked out on this machine.
3. **C11 vs. `xeus-cpp` Header Compatibility**: Once the three repos are inspected in Phase 0, we will verify whether any header relies on C11-only constructs that need thin compatibility shims when included from `xeus-cpp`.
