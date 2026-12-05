<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img alt="Calfon — C11 Machine Learning Notebooks" src="docs/logo.svg" width="420">
  </picture>
</p>

<p align="center">
  <a href="https://colab.research.google.com/github/mancap314/calfon/blob/main/notebooks/colab_quickstart.ipynb"><img src="https://colab.research.google.com/assets/colab-badge.svg" alt="Open In Colab"></a>
  <img src="https://img.shields.io/badge/Standard-C11-00599C?style=flat&logo=c&logoColor=white" alt="Standard: C11">
  <img src="https://img.shields.io/badge/Platforms-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey?style=flat" alt="Platforms: Linux | macOS | Windows">
  <img src="https://img.shields.io/badge/Kernel-LLVM%20clang--repl%20JIT-16a34a?style=flat" alt="Kernel: LLVM clang-repl JIT">
  <img src="https://img.shields.io/badge/Version-0.1.0-0284c7?style=flat" alt="Version: 0.1.0">
</p>

Calfon is an interactive **ISO C11** notebook environment for machine learning. It wires three pure-C11 libraries into one Jupyter kernel so you can wrangle tables, fit models, and plot results in the same live session—then export the experiment as ordinary C.

| Library | Role |
| :--- | :--- |
| [crunch](https://github.com/mancap314/crunch) | Columnar DataFrames with `dplyr`-style chaining, SIMD kernels, and multithreaded execution |
| [crater](https://github.com/mancap314/crater) | Classical ML (linear/logistic models, SVMs, random forests, histogram GBDT, clustering, PCA) with AVX2/FMA or ARM64 NEON, plus a zero-copy bridge from `crunch` |
| [cyplot](https://github.com/mancap314/cyplot) | `ggplot2`-style scientific plots with embedded fonts, rendered inline as PNG or SVG |

Cells run in a dedicated **Calfon (C11)** kernel backed by a persistent LLVM `clang-repl` session (`-x c -std=c11`), so variables, tables, models, and plots stay live in memory across cells (~100 ms per cell). The three libraries are compiled once as native `-O3` shared libraries and pre-loaded into the session.

**Platforms:** Linux x86-64, macOS Intel, macOS Apple Silicon, and native Windows x86-64 (no WSL required).

---

## Quick start

[pixi](https://pixi.sh/) installs JupyterLab, LLVM/`clang-repl`, CMake, Ninja, and the C dependencies into a project-local environment (`.pixi/`). The setup script installs `pixi` if missing, clones and builds the three libraries, and registers the **Calfon (C11)** kernel.

**Linux and macOS:**

```bash
git clone https://github.com/mancap314/calfon.git
cd calfon
chmod +x scripts/setup.sh scripts/build_libs.sh
./scripts/setup.sh
pixi run lab
```

**Windows (PowerShell, native — no WSL):**

```powershell
git clone https://github.com/mancap314/calfon.git
cd calfon
.\scripts\setup.ps1
pixi run lab
```

**Google Colab (zero local install):**

Click [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/mancap314/calfon/blob/main/notebooks/colab_quickstart.ipynb), or run this in Cell 1 of any Colab notebook:

```python
!curl -fsSL https://raw.githubusercontent.com/mancap314/calfon/main/scripts/colab_setup.sh | bash
%load_ext calfon_magic
%calfon_mode on
```

Every subsequent cell runs directly as pure C11 (no `%%calfon` prefix needed; use `%%py` for Python cells, `%%calfon --save file.c` to export, or `%calfon_reset` to reset).

In the JupyterLab launcher, select **Calfon (C11)**. Start any notebook with a single include:

```c
#include "calfon_notebook.h"
```

That prelude loads `crunch`, `crater` (including `crater_crunch.h`), and `cyplot`, unifies `$(obj)` across both `crunch` and `cyplot` via C11 `_Generic`, and provides the inline display and benchmark helpers below.

For manual installation, compiler tuning, and troubleshooting, see [HOWTO.md](HOWTO.md). For design principles, see [PHILOSOPHY.md](PHILOSOPHY.md).

---

## A short session

```c
#include "calfon_notebook.h"

const char *regions[]  = {"EU", "US", "EU", "APAC"};
const int64_t qty[]    = {2, 5, 1, 8};
const double price[]   = {35.0, 20.0, 90.0, 12.5};

CrTable *sales = cr_table_create(3u);
cr_table_add_dict(sales, "region", regions, 4u);
cr_table_add_i64(sales, "qty", qty, 4u);
cr_table_add_f64(sales, "price", price, 4u);

CrTable *big = cr_df_from_table(sales)
    ->filter(cr_ge(col("qty"), lit_i64(2)))
    ->mutate(exprs(as("revenue", cr_mul(col("qty"), col("price")))))
    ->arrange(keys(desc("revenue")))
    ->collect();

calfon_show_table(big, 10u);

DataFrame *df = calfon_to_cyplot(big);
Plot *p = cyplot(df, aes("region", "revenue", .fill = "region"))
    ->geom_col(.width = 0.6)
    ->labs(.title = "Revenue (qty >= 2)", .x = "Region", .y = "Revenue ($)")
    ->theme_minimal()
    ->theme(.legend_position = "none")
    ->keep();

calfon_show_plot(p, 680, 380);
```

`$(obj)` is a C11 `_Generic` macro: on a `CrDf *` it re-binds a saved `crunch` chain, and on a `cyplot` `Plot *` or `DataFrame *` it re-binds that chain—so the same fluent syntax works across both libraries.

---

## Notebook helpers & magics

### Display & benchmarking helpers (`calfon_notebook.h`)

| Helper | What it does |
| :--- | :--- |
| `calfon_show_table(tbl, max_rows)` | Renders a `crunch` `CrTable *` inline as a styled HTML table |
| `calfon_to_cyplot(tbl)` | Converts a `CrTable *` into a `cyplot` `DataFrame *` |
| `calfon_show_plot(p, w, h)` | Renders a `cyplot` `Plot *` inline as PNG |
| `calfon_show_plot_svg(p, w_pt, h_pt)` | Renders a `cyplot` `Plot *` inline as vector SVG |
| `calfon_show_png(path)` | Displays an existing PNG file inline |
| `CALFON_BENCH_START(tag)` / `CALFON_BENCH_END(tag, label)` | Prints wall-clock elapsed time in milliseconds |

### Kernel magics

| Magic | What it does |
| :--- | :--- |
| `%reset` | Restarts the live C11 JIT session and clears declared variables |
| `%%compile` | Compiles and runs the cell as a standalone `-O2` C11 binary |
| `%%save path/to/file.c` | Exports the cell to a standalone `.c` source file |

### Session behavior
- **Re-running cells:** The kernel tracks declared top-level variables so re-running a cell updates existing variables instead of failing with C11 redefinition errors. Run `%reset` (or restart the kernel) if you change a variable's type or want a clean slate.
- **Memory management:** Variables persist in memory across cells—release large tables (`cr_table_release`), matrices (`crater_matrix_destroy`), models (`crater_*_destroy`), and plots (`cyplot_free`) when finished.
- **Compiler fallback:** Cells defining `int main(...)` or starting with `%%compile` are compiled with the native C11 compiler (`gcc`/`clang`). Set `CALFON_KERNEL_ENGINE=cc` before `pixi run lab` to force the compiler backend for all cells.

---

## Example notebooks

| Notebook | What it covers |
| :--- | :--- |
| [notebooks/01_getting_started.ipynb](notebooks/01_getting_started.ipynb) | 5-minute tour of `crunch` tables, an inline `cyplot` chart, and a `crater` model |
| [notebooks/02_data_wrangling_crunch.ipynb](notebooks/02_data_wrangling_crunch.ipynb) | Chained verbs, `->save()` / `$(...)`, grouped window functions, 500k-row benchmark |
| [notebooks/03_scientific_plotting_cyplot.ipynb](notebooks/03_scientific_plotting_cyplot.ipynb) | Scatter + LOESS, faceted histograms, violin/box plots, vector SVG, 10k-point 2D KDE |
| [notebooks/04_end_to_end_ml_workflow.ipynb](notebooks/04_end_to_end_ml_workflow.ipynb) | Full churn pipeline: feature engineering, split & scale, LogisticRegression vs RandomForest vs HistGBDT, plots, `.crtr` binary export |
| [notebooks/colab_quickstart.ipynb](notebooks/colab_quickstart.ipynb) | Google Colab quickstart using `%%calfon` magic (zero local install) |

Run and verify all four notebooks headlessly:

```bash
pixi run verify
```

---

## Performance

Now that **Windows, Linux, and macOS all run the persistent `clang-repl` C11 JIT**, here's how cell execution speed compares to a standard Python Jupyter notebook:

| Cell Type | Python Notebook (`pandas` / `sklearn` / `matplotlib`) | Calfon Notebook (`clang-repl` C11 JIT) | Winner |
| :--- | :--- | :--- | :--- |
| **Setup / import cell** | ~1.5–3.5 s (and ~150–300 MB RAM) | ~100–200 ms | **Calfon (~10–20× faster)** |
| **Tiny toy cell** (e.g. `printf`, 8 rows) | ~5–20 ms | ~80–120 ms (LLVM parse + JIT) | **Python** (though ~0.1 s feels instant in both) |
| **Data wrangling** (100k–5M rows) | Hundreds of ms to many seconds | ~100 ms JIT + ~10–50× faster than `pandas` (~1.2–3× faster than Polars) | **Calfon** |
| **ML training** (`Linear`, `RF`, `HistGBDT`, `PCA`, `KMeans`) | Seconds to tens of seconds | ~100 ms JIT + ~2–40× faster than `scikit-learn` | **Calfon** |
| **Scientific plotting** (1k–100k points, KDE, facets) | ~0.3–4+ s | ~100 ms JIT + ~3–20× faster rendering | **Calfon** |

### Takeaway
Calfon pays a fixed **~80–120 ms LLVM JIT floor** per cell, so Python is technically quicker on trivial one-liners—but the moment a cell does real data processing, model training, or plotting (or even just runs the initial import cell), **Calfon is noticeably faster and uses a fraction of the memory**.

---

## Pixi tasks

| Command | What it does |
| :--- | :--- |
| `pixi run setup-all` | Build `crunch`, `crater`, and `cyplot` and register the kernel |
| `pixi run build-libs` | Clone (if needed) and compile the three libraries into `.calfon/` |
| `pixi run install-kernel` | Register the **Calfon (C11)** kernelspec in the pixi environment |
| `pixi run lab` | Launch JupyterLab in `notebooks/` |
| `pixi run notebook` | Launch classic Jupyter Notebook in `notebooks/` |
| `pixi run verify` | Execute all notebooks headlessly via `nbconvert` |

`build-libs` clones `mancap314/crunch`, `mancap314/crater`, and `mancap314/cyplot` into `.calfon/src/` and installs headers into `.calfon/include/` and shared libraries into `.calfon/lib/` (plus `.calfon/bin/` on Windows). On x86-64 and ARM64, `crunch` and `crater` compile with native SIMD (`-O3 -march=native`). To pull upstream updates, update `.calfon/src/<lib>` (or delete it) and re-run `pixi run build-libs`.

`.calfon/` and `.pixi/` are local and gitignored.

---

## Repository layout

```text
calfon/
├── include/calfon_notebook.h   # one-line notebook prelude & display helpers
├── kernel/
│   ├── calfon_kernel.py        # Calfon (C11) Jupyter kernel (clang-repl JIT + cc fallback)
│   ├── calfon_magic.py         # %%calfon IPython / Google Colab magic extension
│   └── install_kernel.py       # kernelspec installer
├── notebooks/                  # example notebooks + Google Colab quickstart
├── scripts/
│   ├── setup.sh / setup.ps1    # one-command bootstrap (Linux, macOS, Windows)
│   ├── colab_setup.sh          # Google Colab one-cell bootstrap
│   ├── build_libs.sh / .ps1    # clone & compile crunch, crater, and cyplot
│   └── verify_notebooks.py     # headless nbconvert test runner
├── pixi.toml                   # cross-platform environment & tasks
├── HOWTO.md                    # step-by-step setup, tuning & troubleshooting
└── PHILOSOPHY.md               # design principles
```

---

## Exporting to production

Use `%%save my_pipeline.c` in any cell to write standalone C11 code, then compile natively:

**Linux / macOS:**
```bash
cc -std=c11 -O3 -march=native my_pipeline.c \
   -Iinclude -I.calfon/include -L.calfon/lib -Wl,-rpath,.calfon/lib \
   -lcrunch -lcrater -lcyplot -lpthread -lm -o my_pipeline
```

**Windows (MinGW GCC):**
```powershell
gcc -std=c11 -O3 -march=native my_pipeline.c `
    -Iinclude -I.calfon/include -L.calfon/lib `
    -lcrunch -lcrater -lcyplot -lm -o my_pipeline.exe
```

---

## Further reading

- [HOWTO.md](HOWTO.md) — manual setup, performance notes, and troubleshooting
- [PHILOSOPHY.md](PHILOSOPHY.md) — why the stack is C, and what ease-of-use means here
- [PLAN.md](PLAN.md) — implementation plan
- [TODO.md](TODO.md) — implementation checklist
