# HOWTO — Setting Up & Running Calfon C11 Notebooks

**Calfon** is a fast, ergonomic **ISO C11** machine learning notebook environment combining three pure-C11 libraries:

- **[crunch](https://github.com/mancap314/crunch)** — `dplyr`-style columnar DataFrames with fluent chaining, SIMD kernels, and multithreaded execution
- **[crater](https://github.com/mancap314/crater)** — Classical ML algorithms with AVX2/FMA (and ARM64 NEON) acceleration and a zero-copy `crunch` bridge
- **[cyplot](https://github.com/mancap314/cyplot)** — `ggplot2`-style scientific plotting with embedded fonts and inline PNG/SVG rendering

Behind the scenes, Calfon runs a dedicated **`Calfon (C11)`** Jupyter kernel backed by LLVM's **`clang-repl`** in true C11 mode (`-x c -std=c11`), giving you persistent variables across cells, sub-second incremental execution, and native `-O3` library performance.

---

## 1. Quick Start (Automated 1-Command Setup)

All dependencies (JupyterLab, LLVM/`clang-repl`, CMake, Ninja, `sqlite3`, `zstd`, `zlib`, `expat`, `minizip`) are managed automatically in an isolated project environment via **[pixi](https://pixi.sh/)** (`conda-forge`). You do **not** need `sudo` or system-wide package installs on Linux or macOS.

### Linux & macOS (Intel and Apple Silicon)

```bash
git clone <your-calfon-repo-url> calfon
cd calfon
chmod +x scripts/setup.sh scripts/build_libs.sh
./scripts/setup.sh
```

Then launch JupyterLab:

```bash
pixi run lab
```

### Windows (100% Native)

All three libraries (`crunch`, `crater`, `cyplot`), `pixi`, and JupyterLab run natively on Windows — no WSL2 required:

```powershell
git clone <your-calfon-repo-url> calfon
cd calfon
.\scripts\setup.ps1
```

Then launch JupyterLab:

```powershell
pixi run lab
```

---

## 2. Manual Step-by-Step Setup

If you prefer to run each step yourself (Linux, macOS, or Windows):

### Step 1: Install `pixi`
```bash
curl -fsSL https://pixi.sh/install.sh | bash
export PATH="$HOME/.pixi/bin:$PATH"
```

### Step 2: Provision the Isolated Toolchain & JupyterLab
```bash
pixi install
```
This installs `jupyterlab`, `ipykernel`, `nbconvert`, `clang` / `clang-repl`, `cmake`, `ninja`, `pkg-config`, and `crunch`'s C libraries (`sqlite`, `zstd`, `zlib`, `expat`, `libminizip`) inside `.pixi/`.

### Step 3: Clone & Compile `crunch`, `crater`, and `cyplot`
```bash
pixi run build-libs
```
This runs `scripts/build_libs.sh`, which:
1. Clones `crunch`, `crater`, and `cyplot` into `.calfon/src/`
2. Compiles each library in `Release` mode (`-O3 -march=native` where supported) as shared libraries
3. Installs headers into `.calfon/include/` and shared libraries (`libcrunch`, `libcrater`, `libcyplot`) into `.calfon/lib/`

### Step 4: Register the `Calfon (C11)` Jupyter Kernel
```bash
pixi run install-kernel
```

### Step 5: Launch JupyterLab
```bash
pixi run lab
```

---

## 3. Working in Calfon Notebooks

### Starting a New Notebook
1. In JupyterLab's **Launcher**, click **Calfon (C11)**.
2. Start your first cell with the single-line prelude:
   ```c
   #include "calfon_notebook.h"
   ```
   This automatically includes `crunch`, `crater`, `crater_crunch.h`, and `cyplot`, unifies `$(obj)` across both `crunch` and `cyplot` via C11 `_Generic`, and provides inline display helpers.

### Built-In Notebook Helpers

| Helper | What It Does |
| :--- | :--- |
| `calfon_show_table(tbl, max_rows)` | Renders a `crunch` `CrTable*` as a styled HTML table inline |
| `calfon_to_cyplot(tbl)` | Converts a `crunch` `CrTable*` into a `cyplot` `DataFrame*` |
| `calfon_show_plot(p, w, h)` | Renders a `cyplot` `Plot*` inline as PNG |
| `calfon_show_plot_svg(p, w_pt, h_pt)` | Renders a `cyplot` `Plot*` inline as crisp vector SVG |
| `calfon_show_png(path)` | Displays any PNG file inline |
| `CALFON_BENCH_START(tag)` / `CALFON_BENCH_END(tag, label)` | Measures and prints wall-clock elapsed time in milliseconds |

### Kernel Magics

| Magic | Behavior |
| :--- | :--- |
| `%reset` | Resets the live `clang-repl` C11 session (clears declared variables without restarting Jupyter) |
| `%%compile` | Compiles and runs the cell as a standalone `-O2` C11 binary |
| `%%save path/to/file.c` | Exports a notebook cell directly to a standalone C11 source file for production |

### Included Example Notebooks
Open any of the four notebooks in `notebooks/`:
1. `01_getting_started.ipynb` — 5-minute tour across `crunch`, `cyplot`, and `crater`
2. `02_data_wrangling_crunch.ipynb` — Chaining verbs, `->save()` / `$(...)`, window functions, and a 500k-row benchmark
3. `03_scientific_plotting_cyplot.ipynb` — Scatter + LOESS, faceted histograms, violin/boxplots (SVG), and a 10k-point 2D KDE benchmark
4. `04_end_to_end_ml_workflow.ipynb` — Full churn modeling workflow (`crunch` → `crater` → `cyplot` + `.crtr` binary serialization)

To run and validate all four notebooks non-interactively from the terminal:
```bash
pixi run verify
```

---

## 4. Performance Tips

- **Native SIMD**: `scripts/build_libs.sh` enables `-O3 -march=native` for `crunch` and `crater`, activating AVX2/FMA on x86-64 and NEON on Apple Silicon / ARM64.
- **Zero-Copy Handoff**: Prefer `crater_crunch_i64_view(...)`, `crater_crunch_f64_view(...)`, and `crater_crunch_hist_gbdt_*_fit(...)` when passing `crunch` tables to `crater`.
- **Interactive Memory Hygiene**: Because variables persist across cells in `clang-repl`, free large tables (`cr_table_release`), matrices (`crater_matrix_destroy`), models (`crater_*_destroy`), and plots (`cyplot_free`) when you no longer need them.
- **Production Export**: Once an experiment is ready, use `%%save my_pipeline.c` and compile with:
  ```bash
  cc -std=c11 -O3 -march=native my_pipeline.c \
     -Iinclude -I.calfon/include -L.calfon/lib -Wl,-rpath,.calfon/lib \
     -lcrunch -lcrater -lcyplot -lpthread -lm -o my_pipeline
  ```

---

## 5. Troubleshooting

- **Redefinition error when re-running a cell**: In an interactive C11 REPL, re-declaring a variable with the same name (e.g., `CrTable *sales = ...;`) in the same scope triggers a C redefinition error. Either reassign (`sales = ...;`), run `%reset`, or click **Kernel → Restart Kernel**.
- **Switching kernel engines**: By default, `calfon_kernel` uses `clang-repl` for persistent state and automatically falls back to `cc` for cells defining `int main(...)`. You can force the compiler backend via `CALFON_KERNEL_ENGINE=cc pixi run lab`.
- **Updating `crunch`, `crater`, or `cyplot`**: Pull updates inside `.calfon/src/<lib>` (or remove `.calfon/src/<lib>`) and re-run `pixi run build-libs`.
- **macOS Gatekeeper / library paths**: `scripts/build_libs.sh` sets `@rpath` install names and `calfon_kernel.py` exports `DYLD_LIBRARY_PATH` automatically; if running standalone binaries manually, pass `-Wl,-rpath,.calfon/lib`.
