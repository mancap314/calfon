/*
 * calfon_notebook.h — Single-line prelude for Calfon C11 Jupyter notebooks.
 *
 * Unifies:
 *   1. crunch  (columnar DataFrame manipulation, dplyr-style chaining)
 *   2. crater  (classical ML modeling + zero-copy crunch bridge)
 *   3. cyplot  (ggplot2-style scientific plotting)
 *
 * Also provides:
 *   - Unified C11 _Generic $(obj) binding for BOTH crunch (CrDf*) and cyplot (Plot*, DataFrame*)
 *   - calfon_to_cyplot(CrTable*) bridge from crunch tables to cyplot DataFrames
 *   - Inline Jupyter rendering helpers: calfon_show_plot, calfon_show_png,
 *     calfon_show_svg_file, calfon_show_table
 *   - Lightweight wall-clock benchmark macros: CALFON_BENCH_START / CALFON_BENCH_END
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef CALFON_NOTEBOOK_H
#define CALFON_NOTEBOOK_H

#if defined(_WIN32)
#include <fcntl.h>
#include <io.h>
#include <stdarg.h>
#include <sys/stat.h>
#endif

#include <math.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

/* Suppress colliding $ / $$ definitions across crunch and cyplot */
#define CR_NO_SHORT_NAMES
#define CYPLOT_NO_DOLLAR

#include "crunch/crunch.h"
#include "crater/crater.h"
#include "crater/crater_crunch.h"
#include "cyplot.h"

/* ------------------------------------------------------------------------- */
/* 1. Re-enable ergonomic crunch short names & unify $(obj) via C11 _Generic */
/* ------------------------------------------------------------------------- */
static inline CyPlot *_calfon_bind_plot(CyPlot *p) { return p->bind(p); }
static inline CyDataFrame *_calfon_bind_cydf(CyDataFrame *d) { return d->bind(d); }

#define $(obj) (_Generic((obj),             \
    CrDf *: cr_df_bind,                     \
    CyPlot *: _calfon_bind_plot,            \
    CyDataFrame *: _calfon_bind_cydf)(obj))

#define col(name) cr_col(name)
#define lit_i64(v) cr_lit_i64(v)
#define lit_f64(v) cr_lit_f64(v)
#define lit_bool(v) cr_lit_bool(v)
#define lit_str(v) cr_lit_str(v)
#define as(alias, expr) cr_as(alias, expr)
#define is_na(expr) cr_is_na(expr)
#define coalesce(a, b) cr_coalesce(a, b)

#define cols(...) CR_COLS(__VA_ARGS__)
#define all_cols CR_ALL_COLS
#define exprs(...) CR_EXPRS(__VA_ARGS__)
#define keys(...) CR_KEYS(__VA_ARGS__)
#define aggs(...) CR_AGGS(__VA_ARGS__)
#define renames(...) CR_RENAMES(__VA_ARGS__)
#define on(...) CR_ON(__VA_ARGS__)
#define on_pair(l, r) CR_ON_PAIR(l, r)

#define win_row_number() cr_win_row_number()
#define win_count() cr_win_count()
#define win_sum(e) cr_win_sum(e)
#define win_mean(e) cr_win_mean(e)
#define win_min(e) cr_win_min(e)
#define win_max(e) cr_win_max(e)
#define win_lag(e, off, def) cr_win_lag(e, off, def)
#define win_lead(e, off, def) cr_win_lead(e, off, def)

#define asc(c) cr_asc(c)
#define desc(c) cr_desc(c)
#define agg_count(out) cr_agg_count(out)
#define agg_sum(c, out) cr_agg_sum(c, out)
#define agg_mean(c, out) cr_agg_mean(c, out)
#define agg_min(c, out) cr_agg_min(c, out)
#define agg_max(c, out) cr_agg_max(c, out)
#define agg_var(c, out) cr_agg_var(c, out)
#define agg_sd(c, out) cr_agg_sd(c, out)
#define agg_n_distinct(c, out) cr_agg_n_distinct(c, out)
#define agg_median(c, out) cr_agg_median(c, out)
#define agg_quantile(c, p, out) cr_agg_quantile(c, p, out)

/* ------------------------------------------------------------------------- */
/* 2. High-resolution wall-clock timing & benchmark macros                   */
/* ------------------------------------------------------------------------- */
static inline double calfon_now_ms(void) {
#if defined(CLOCK_MONOTONIC)
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec * 1000.0 + (double)ts.tv_nsec / 1e6;
#else
    return (double)clock() * 1000.0 / (double)CLOCKS_PER_SEC;
#endif
}

static double _calfon_bench_t0 = 0.0;
#define CALFON_BENCH_START(tag)                                                \
    do {                                                                       \
        (void)#tag;                                                            \
        _calfon_bench_t0 = calfon_now_ms();                                    \
    } while (0)
#define CALFON_BENCH_END(tag, label)                                           \
    do {                                                                       \
        (void)#tag;                                                            \
        double _calfon_dt = calfon_now_ms() - _calfon_bench_t0;                \
        printf("[bench] %s: %.2f ms\n", (label), _calfon_dt);                  \
        fflush(stdout);                                                        \
    } while (0)

/* On Windows clang-repl, route printf directly to unbuffered FD 1 so cell
 * output streams immediately without UCRT/MSVCRT pipe buffering mismatch. */
#if defined(_WIN32) && defined(CALFON_INTERACTIVE)
static inline int calfon_printf(const char *fmt, ...) {
    char stack_buf[4096];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(stack_buf, sizeof(stack_buf), fmt, ap);
    va_end(ap);
    if (n > 0) {
        size_t len = (size_t)n < sizeof(stack_buf) ? (size_t)n : sizeof(stack_buf) - 1u;
        _write(1, stack_buf, (unsigned int)len);
    }
    return n;
}
#define printf calfon_printf
#endif

/* ------------------------------------------------------------------------- */
/* 3. Inline Jupyter MIME display protocol helpers                           */
/* ------------------------------------------------------------------------- */
static inline unsigned long long calfon_unique_id(void) {
    /* crater_wall_time_sec() uses Win32 QPC on Windows and CLOCK_MONOTONIC on POSIX */
    unsigned long long ns = (unsigned long long)(crater_wall_time_sec() * 1e9);
    static unsigned long long _seq = 0ULL;
    return (ns << 8) ^ (++_seq);
}

static inline void calfon_make_tmp_path(char *buf, size_t sz, const char *kind, const char *ext) {
    unsigned long long uid = calfon_unique_id();
    const char *dir = getenv("CALFON_TMP_DIR");
    if (dir && dir[0]) {
        snprintf(buf, sz, "%s/calfon_tmp_%s_%llx.%s", dir, kind, uid, ext);
    } else {
        snprintf(buf, sz, "calfon_tmp_%s_%llx.%s", kind, uid, ext);
    }
}

static inline void calfon_emit_mime_file(const char *mime, const char *path) {
    printf("@@CALFON_MIME:%s:FILE:%s@@\n", mime, path);
    fflush(stdout);
}

static inline void calfon_show_png(const char *path) {
    calfon_emit_mime_file("image/png", path);
}

static inline void calfon_show_svg_file(const char *path) {
    calfon_emit_mime_file("image/svg+xml", path);
}

static inline void calfon_show_html_file(const char *path) {
    calfon_emit_mime_file("text/html", path);
}

/* Render a kept cyplot Plot* directly inline in Jupyter as PNG */
static inline int calfon_show_plot(Plot *p, int width, int height) {
    if (!p) {
        fprintf(stderr, "[calfon] calfon_show_plot: NULL plot (%s)\n",
                cyplot_last_error());
        return -1;
    }
    char path[512];
    calfon_make_tmp_path(path, sizeof(path), "plot", "png");
    int rc = $(p)->save_png(path, width, height);
    if (rc != 0) {
        fprintf(stderr, "[calfon] cyplot save_png failed: %s\n",
                cyplot_last_error());
        cyplot_clear_error();
        return rc;
    }
    calfon_show_png(path);
    return 0;
}

/* Render a kept cyplot Plot* directly inline in Jupyter as crisp vector SVG */
static inline int calfon_show_plot_svg(Plot *p, double width_pt, double height_pt) {
    if (!p) {
        fprintf(stderr, "[calfon] calfon_show_plot_svg: NULL plot (%s)\n",
                cyplot_last_error());
        return -1;
    }
    char path[512];
    calfon_make_tmp_path(path, sizeof(path), "plot", "svg");
    int rc = $(p)->save_svg(path, width_pt, height_pt);
    if (rc != 0) {
        fprintf(stderr, "[calfon] cyplot save_svg failed: %s\n",
                cyplot_last_error());
        cyplot_clear_error();
        return rc;
    }
    calfon_show_svg_file(path);
    return 0;
}

/* Render a crunch CrTable* as a clean HTML table inline in Jupyter */
static inline void calfon_show_table(const CrTable *tbl, size_t max_rows) {
    if (!tbl) {
        printf("<NULL CrTable>\n");
        return;
    }
    char path[512];
    calfon_make_tmp_path(path, sizeof(path), "tbl", "html");

    size_t cap = 65536u;
    size_t pos = 0u;
    char *buf = (char *)malloc(cap);
    if (!buf) {
        cr_table_print(tbl, max_rows);
        return;
    }

#define _CF_APPEND(...)                                                        \
    do {                                                                       \
        int _n = snprintf(buf + pos, cap - pos, __VA_ARGS__);                  \
        if (_n > 0) {                                                          \
            if (pos + (size_t)_n >= cap) {                                     \
                while (pos + (size_t)_n + 1u >= cap) cap *= 2u;                \
                char *_nb = (char *)realloc(buf, cap);                         \
                if (!_nb) { free(buf); return; }                               \
                buf = _nb;                                                     \
                _n = snprintf(buf + pos, cap - pos, __VA_ARGS__);              \
            }                                                                  \
            pos += (size_t)_n;                                                 \
        }                                                                      \
    } while (0)

    size_t shown = tbl->n_rows < max_rows ? tbl->n_rows : max_rows;
    _CF_APPEND(
            "<div style=\"font-family:system-ui,-apple-system,sans-serif;font-size:13px;\">"
            "<div style=\"margin-bottom:4px;color:#555;\"><strong>CrTable</strong> "
            "(%lu rows &times; %lu cols%s)</div>"
            "<table style=\"border-collapse:collapse;border:1px solid #ddd;\">"
            "<thead><tr style=\"background:#f6f8fa;\">",
            (unsigned long)tbl->n_rows, (unsigned long)tbl->n_cols,
            shown < tbl->n_rows ? ", truncated" : "");

    for (size_t c = 0; c < tbl->n_cols; ++c) {
        _CF_APPEND(
                "<th style=\"padding:6px 10px;border:1px solid #ddd;text-align:left;\">"
                "%s<br><span style=\"font-weight:normal;font-size:11px;color:#666;\">%s</span></th>",
                tbl->cols[c].name, cr_dtype_name(tbl->cols[c].dtype));
    }
    _CF_APPEND("</tr></thead><tbody>");

    for (size_t r = 0; r < shown; ++r) {
        _CF_APPEND("<tr>");
        for (size_t c = 0; c < tbl->n_cols; ++c) {
            const CrColumn *col_ptr = &tbl->cols[c];
            _CF_APPEND("<td style=\"padding:5px 10px;border:1px solid #eee;\">");
            if (!cr_column_is_valid(col_ptr, r)) {
                _CF_APPEND("<span style=\"color:#999;font-style:italic;\">NA</span>");
            } else {
                switch (col_ptr->dtype) {
                case CR_TYPE_I32:
                    _CF_APPEND("%d", ((const int32_t *)col_ptr->data)[r]);
                    break;
                case CR_TYPE_I64:
                case CR_TYPE_DATE32:
                case CR_TYPE_TIMESTAMP_US:
                    _CF_APPEND("%lld", (long long)((const int64_t *)col_ptr->data)[r]);
                    break;
                case CR_TYPE_F64:
                    _CF_APPEND("%.4g", ((const double *)col_ptr->data)[r]);
                    break;
                case CR_TYPE_BOOL:
                    _CF_APPEND("%s", ((const uint8_t *)col_ptr->data)[r] ? "true" : "false");
                    break;
                case CR_TYPE_STR:
                case CR_TYPE_DICT: {
                    CrStringView sv = cr_column_get_sv(col_ptr, r);
                    _CF_APPEND("%.*s", (int)sv.len, cr_sv_ptr(&sv));
                    break;
                }
                }
            }
            _CF_APPEND("</td>");
        }
        _CF_APPEND("</tr>");
    }

    _CF_APPEND("</tbody></table></div>");
#undef _CF_APPEND

#if defined(_WIN32)
    int fd = _open(path, _O_WRONLY | _O_CREAT | _O_TRUNC | _O_BINARY, _S_IREAD | _S_IWRITE);
    if (fd >= 0) {
        _write(fd, buf, (unsigned int)pos);
        _close(fd);
    }
#else
    FILE *f = fopen(path, "w");
    if (f) {
        fwrite(buf, 1u, pos, f);
        fclose(f);
    }
#endif
    free(buf);
    calfon_show_html_file(path);
}

/* ------------------------------------------------------------------------- */
/* 4. Bridge: Convert a crunch CrTable* directly into a cyplot DataFrame*    */
/* ------------------------------------------------------------------------- */
static inline DataFrame *calfon_to_cyplot(const CrTable *tbl) {
    if (!tbl || tbl->n_rows == 0 || tbl->n_cols == 0) {
        return NULL;
    }
    int n = (int)tbl->n_rows;
    DataFrame *df = df_new()->keep();

    for (size_t c = 0; c < tbl->n_cols; ++c) {
        const CrColumn *col_ptr = &tbl->cols[c];
        if (col_ptr->dtype == CR_TYPE_F64) {
            double *buf = (double *)malloc((size_t)n * sizeof(double));
            const double *src = (const double *)col_ptr->data;
            for (int r = 0; r < n; ++r) {
                buf[r] = cr_column_is_valid(col_ptr, (size_t)r) ? src[r] : NAN;
            }
            $(df)->col_d(col_ptr->name, buf, n);
            free(buf);
        } else if (col_ptr->dtype == CR_TYPE_I64 || col_ptr->dtype == CR_TYPE_I32 ||
                   col_ptr->dtype == CR_TYPE_BOOL) {
            double *buf = (double *)malloc((size_t)n * sizeof(double));
            for (int r = 0; r < n; ++r) {
                if (!cr_column_is_valid(col_ptr, (size_t)r)) {
                    buf[r] = NAN;
                } else if (col_ptr->dtype == CR_TYPE_I64) {
                    buf[r] = (double)((const int64_t *)col_ptr->data)[r];
                } else if (col_ptr->dtype == CR_TYPE_I32) {
                    buf[r] = (double)((const int32_t *)col_ptr->data)[r];
                } else {
                    buf[r] = (double)((const uint8_t *)col_ptr->data)[r];
                }
            }
            $(df)->col_d(col_ptr->name, buf, n);
            free(buf);
        } else if (col_ptr->dtype == CR_TYPE_STR || col_ptr->dtype == CR_TYPE_DICT) {
            char **strs = (char **)calloc((size_t)n, sizeof(char *));
            for (int r = 0; r < n; ++r) {
                if (cr_column_is_valid(col_ptr, (size_t)r)) {
                    CrStringView sv = cr_column_get_sv(col_ptr, (size_t)r);
                    strs[r] = (char *)malloc((size_t)sv.len + 1u);
                    memcpy(strs[r], cr_sv_ptr(&sv), sv.len);
                    strs[r][sv.len] = '\0';
                }
            }
            $(df)->col_s(col_ptr->name, (const char *const *)strs, n);
            for (int r = 0; r < n; ++r) free(strs[r]);
            free(strs);
        }
    }
    return df;
}

#endif /* CALFON_NOTEBOOK_H */
