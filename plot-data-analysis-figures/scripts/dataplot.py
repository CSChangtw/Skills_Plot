#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CSChangtw
"""dataplot.py — 資料分析圖繪製引擎 v1.5.0（plot-data-analysis-figures）

子指令
  inspect    資料檔 [--goal 目的]                      盤點欄位、缺值、樣本數並推薦圖型
  candidates 資料檔 --types a,b,c [欄位參數]            用同一份資料畫多種候選圖供挑選
  plot       資料檔 --type 圖型 [欄位參數] -o 檔名       單圖
  compose    spec.json -o 檔名                         多子圖組圖（規格檔）
  palettes   [-o 檔名]                                 配色預覽與色覺檢核
  colors     參考圖.png [--top 8]                       由參考圖取主色（只取樣式，不取數值）
  sample     [資料夾]                                  產生模擬範例資料
  types / journals                                    列出圖型／期刊尺寸
沙盒呼叫：import dataplot; dataplot.run("plot a.csv --type box --x 組別 --y 強度 -o fig")
結束碼：0 通過｜1 有「須修正」項目｜2 參數或資料錯誤｜3 缺中文字型
只用 numpy、pandas、matplotlib、scipy、Pillow（取色）；不連網。
"""
import argparse, json, math, os, re, shlex, sys, warnings
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.colors import LinearSegmentedColormap, to_rgb, to_hex, TwoSlopeNorm
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Ellipse, Rectangle
from scipy import stats

VERSION = "1.5.0"
MM = 1 / 25.4
INK, MUTED, GRID = "#222222", "#6B6B6B", "#E3E3E3"

# ── 期刊尺寸（狀態：官方＝官網原文；二手＝經第三方整理，投稿前須自行核對） ──
JOURNALS = {
    "nature":   dict(widths={"single": 89, "onehalf": 120, "double": 183}, max_h=170, fmin=5, fmax=7, base=6.5,
                     label=("lower", 8), line=0.5, status="官方（Nature research figure guide）"),
    "science":  dict(widths={"single": 57, "onehalf": 121, "double": 184}, max_h=None, fmin=5, fmax=None, base=7,
                     label=("upper", 10), line=0.5, status="二手（官網無法直接讀取）"),
    "cell":     dict(widths={"single": 85, "onehalf": 114, "double": 174}, max_h=None, fmin=6, fmax=8, base=7,
                     label=("upper", 8), line=0.5, status="二手（官網無法直接讀取）"),
    "elsevier": dict(widths={"single": 90, "onehalf": 140, "double": 190}, max_h=None, fmin=7, fmax=None, base=7.5,
                     label=("paren", 8), line=0.5, status="官方（Elsevier artwork sizing）；子圖標號為本技能預設"),
    "report":   dict(widths={"single": 80, "onehalf": 120, "double": 160}, max_h=230, fmin=8, fmax=None, base=9,
                     label=("paren", 10), line=0.6, status="本技能預設（A4 報告），非期刊規定"),
}
# ── 配色：okabe＝Okabe–Ito（預設）；journal 色碼取自 Academic Figure Skill（Apache-2.0）；其餘自訂。
#    順序依色覺模擬重排：原 journal 第 2、3 色為紅、綠，綠色盲模擬色差僅約 2 ──
PALETTES = {
    "okabe":   ["#0072B2", "#D55E00", "#56B4E9", "#CC79A7", "#E69F00", "#009E73"],
    "journal": ["#2166AC", "#F1A340", "#B2182B", "#762A83", "#1B7837", "#666666"],
    "calm":    ["#2B5C8A", "#D98032", "#4FA3A0", "#8C3B4A", "#A79BC8", "#7A7A7A"],
    "mono":    ["#1A1A1A", "#8C8C8C", "#525252", "#BDBDBD", "#707070", "#D9D9D9"],
}
SEQ = {"blue": ["#F7FBFF", "#6BAED6", "#08306B"], "cividis": "cividis", "viridis": "viridis",
       "grey": ["#F7F7F7", "#969696", "#1A1A1A"]}
DIV = ["#2166AC", "#F7F7F7", "#B2182B"]
MARKERS = ["o", "s", "^", "D", "v", "P"]
DASHES = ["-", (0, (5, 2)), (0, (1.2, 1.4)), (0, (6, 2, 1.2, 2)), (0, (3, 1.2)), (0, (8, 2))]
HATCH = ["", "////", "....", "\\\\\\\\", "xxxx", "----"]
ERR = {"sd": "標準差 SD", "sem": "標準誤 SEM", "ci95": "95% 信賴區間", "none": ""}
ERR_EN = {"sd": "SD", "sem": "SEM", "ci95": "95% CI", "none": ""}


class PlotError(Exception):
    pass


# ───────────────────────── 字型與資料 ─────────────────────────
CJK_NAMES = ["Noto Sans CJK TC", "Noto Sans TC", "Source Han Sans TC", "Microsoft JhengHei", "PingFang TC",
             "Heiti TC", "Noto Sans CJK JP", "Noto Sans CJK SC", "WenQuanYi Zen Hei", "Arial Unicode MS"]


def setup_fonts(extra=None):
    if extra:
        fm.fontManager.addfont(extra)
    have = {f.name for f in fm.fontManager.ttflist}
    latin = [n for n in ("Arial", "Helvetica", "Liberation Sans", "DejaVu Sans") if n in have][:1]
    cjk = [fm.FontProperties(fname=extra).get_name()] if extra else [n for n in CJK_NAMES if n in have][:1]
    return latin + cjk + ["DejaVu Sans"], (cjk[0] if cjk else None)


def has_cjk(s):
    return bool(re.search(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]", str(s)))


def read_table(path, sheet=None):
    p = Path(path)
    if not p.exists():
        raise PlotError(f"找不到資料檔：{p}")
    ext = p.suffix.lower()
    if ext in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(p, sheet_name=sheet if sheet is not None else 0)
    if ext == ".json":
        return pd.read_json(p)
    for enc in ("utf-8-sig", "cp950", "utf-16"):
        try:
            return pd.read_csv(p, encoding=enc, sep="\t" if ext == ".tsv" else ",")
        except (UnicodeError, UnicodeDecodeError):
            continue
    raise PlotError("無法判斷 CSV 編碼，請另存為 UTF-8")


def is_num(s):
    return pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)


def need(p, *keys):
    miss = [k for k in keys if not p.get(k)]
    if miss:
        raise PlotError(f"圖型 {p['type']} 缺少欄位參數：{', '.join(miss)}")


def aslist(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [x.strip() for x in str(v).split(",") if x.strip()]


def uniq(s, order=None):
    seen = list(dict.fromkeys(s.dropna().tolist()))
    if order:
        order = aslist(order)
        m = {str(x): x for x in seen}
        lost = [o for o in order if str(o) not in m]
        if lost:
            raise PlotError(f"order 中有資料沒有的類別：{lost}")
        return [m[str(o)] for o in order] + [x for x in seen if str(x) not in [str(o) for o in order]]
    return seen


def spread(v, kind):
    v = np.asarray(v, float)
    n = len(v)
    if n < 2 or kind == "none":
        return np.nan
    sd = v.std(ddof=1)
    return {"sd": sd, "sem": sd / math.sqrt(n), "ci95": stats.t.ppf(.975, n - 1) * sd / math.sqrt(n)}[kind]


# ───────────────────────── 繪圖情境 ─────────────────────────
class Ctx:
    """全圖共用：同一類別在所有子圖固定同色、同符號；並累積檢核與統計紀錄。"""

    def __init__(self, spec):
        self.spec = spec
        self.j = JOURNALS[spec.get("journal", "elsevier")]
        self.fs = float(spec.get("font_size") or self.j["base"])
        self.lw = float(spec.get("line_width") or 1.2)
        self.pal = PALETTES[spec.get("palette", "okabe")] if not isinstance(spec.get("palette"), list) else spec["palette"]
        self.fixed = {str(k): v for k, v in (spec.get("color_map") or {}).items()}
        taken = {to_hex(v) for v in self.fixed.values()}      # 已指定之顏色不再自動配給其他類別
        self.auto = [c for c in self.pal if to_hex(c) not in taken] or self.pal
        self.order, self.notes, self.stats, self.used = [], [], [], set()
        self.lang = spec.get("lang", "zh")
        self.seqname = spec.get("sequential", "blue")

    def idx(self, name):
        name = str(name)
        if name not in self.order:
            self.order.append(name)
            free = [n for n in self.order if n not in self.fixed]
            if len(free) == len(self.auto) + 1:
                self.note("須修正", "類別過多", f"自動配色之類別超過 {len(self.auto)} 種，顏色已重複；請合併為「其他」、分面，或對不需分色的子圖指定單一 color")
        return self.order.index(name)

    def color(self, name):
        i = self.idx(name)
        c = self.fixed.get(str(name))
        if c is None:
            free = [n for n in self.order if n not in self.fixed]
            c = self.auto[free.index(str(name)) % len(self.auto)]
        self.used.add((str(name), to_hex(c)))
        return c

    def marker(self, name):
        return MARKERS[self.idx(name) % len(MARKERS)]

    def dash(self, name):
        return DASHES[self.idx(name) % len(DASHES)]

    def note(self, level, item, msg):
        if (level, item, msg) not in self.notes:
            self.notes.append((level, item, msg))

    def seq(self, name=None):
        v = SEQ.get(name or self.seqname, name or self.seqname)
        if isinstance(v, str):
            if v.lower() in ("jet", "rainbow", "hsv", "gist_rainbow", "nipy_spectral"):
                raise PlotError(f"不得使用 {v} 色譜，因為明度非單調，會扭曲數值大小的判讀")
            return plt.get_cmap(v)
        return LinearSegmentedColormap.from_list("seq", v)

    def t(self, zh, en):
        return zh if self.lang == "zh" else en


def clean(df, cols, ctx, pid, numeric=()):
    """只取需要欄位並移除缺值；移除筆數一律回報，不得靜默。"""
    cols = list(dict.fromkeys(c for c in cols if c))
    lost = [c for c in cols if c not in df.columns]
    if lost:
        raise PlotError(f"資料沒有這些欄位：{lost}；現有欄位：{list(df.columns)}")
    d = df[cols].copy()
    for c in numeric:
        if c:
            raw = d[c].notna()
            d[c] = pd.to_numeric(d[c], errors="coerce")
            bad = int((raw & d[c].isna()).sum())
            if bad:
                ctx.note("待確認", "非數值", f"子圖 {pid}：欄位「{c}」有 {bad} 筆無法轉為數值，已排除")
    n0 = len(d)
    d = d.dropna()
    if n0 - len(d):
        ctx.note("待確認", "排除資料", f"子圖 {pid}：{n0} 筆中排除 {n0 - len(d)} 筆缺值，請於圖說交代")
    if d.empty:
        raise PlotError(f"子圖 {pid}：清理後沒有可用資料")
    return d


def jitter(n, w, seed=7):
    return np.random.default_rng(seed).uniform(-w, w, n)


def dots(ax, x, y, c, ctx, size=9, alpha=.75, z=4, **k):
    ax.scatter(x, y, s=size, color=c, alpha=alpha, edgecolors="white", linewidths=.35, zorder=z,
               rasterized=len(np.atleast_1d(x)) > 20000, **k)


def rec(ctx, pid, **k):
    ctx.stats.append({"子圖": pid, **k})


def neg(t):
    """圖面文字之負號一律用 U+2212。"""
    return re.sub(r"-(?=[\d.])", "−", t)


def pval(p):
    return "p < 0.001" if p < .001 else f"p = {p:.3f}"


def run_tests(ax, groups, pos, p, ctx):
    """只在使用者指定 test 時執行；多重比較以 Holm 校正；標精確 p 值。"""
    test = p.get("test")
    if not test:
        return
    fn = {"welch": lambda a, b: stats.ttest_ind(a, b, equal_var=False).pvalue,
          "mannwhitney": lambda a, b: stats.mannwhitneyu(a, b, alternative="two-sided").pvalue}.get(test)
    if fn is None:
        raise PlotError("test 只支援 welch、mannwhitney（獨立組）；配對資料請用 paired 圖型")
    names = [str(g) for g in groups]
    pairs = p.get("pairs")
    if isinstance(pairs, str):
        pairs = [x.split(":") for x in pairs.split(",")]
    if not pairs:
        pairs = [(names[0], b) for b in names[1:]]
    vals = {str(k): v for k, v in groups.items()}
    for a, b in pairs:
        if a not in vals or b not in vals:
            raise PlotError(f"pairs 中找不到組別：{a}:{b}")
    raw = [fn(vals[a], vals[b]) for a, b in pairs]
    o = np.argsort(raw)
    adj = np.empty(len(raw))
    run_ = 0
    for r, i in enumerate(o):
        run_ = max(run_, min(1, raw[i] * (len(raw) - r)))
        adj[i] = run_
    lo, hi = ax.get_ylim()
    h = (hi - lo) * .085
    top = max(v.max() for v in vals.values())
    top = max(top, hi - (hi - lo) * .05)
    for k, ((a, b), q) in enumerate(sorted(zip(pairs, adj), key=lambda t: abs(pos[t[0][0]] - pos[t[0][1]]))):
        y = top + h * (k + .35)
        xa, xb = pos[a], pos[b]
        ax.plot([xa, xa, xb, xb], [y - h * .2, y, y, y - h * .2], color=INK, lw=.6, clip_on=False)
        ax.text((xa + xb) / 2, y + h * .06, pval(q), ha="center", va="bottom", fontsize=max(ctx.fs - .5, ctx.j["fmin"]))
    ax.set_ylim(lo, top + h * (len(pairs) + .75))
    for (a, b), r, q in zip(pairs, raw, adj):
        rec(ctx, p["id"], 比較=f"{a} vs {b}", 檢定=test, 原始p=float(r), Holm校正p=float(q))


# ───────────────────────── 圖型 ─────────────────────────
def summary_check(d, keys, ec, p, ctx):
    """已彙整之平均值＋誤差欄：每組須唯一，且須說明誤差種類。"""
    if d.duplicated([k for k in keys if k]).any():
        raise PlotError("使用 error_col 時每組只能有一列；若為原始資料請移除 error_col 由程式計算")
    if (d[ec] < 0).any():
        raise PlotError("誤差欄不可為負值")
    p["_interval"] = p.get("interval_label")
    if not p["_interval"]:
        ctx.note("須修正", "區間定義", f"子圖 {p['id']}：請以 interval_label 說明誤差欄種類（SD、SEM 或 95% CI）")
        p["_interval"] = "種類未說明"
    ctx.note("待確認", "彙整值", f"子圖 {p['id']}：使用已彙整之平均值，無法顯示原始點；請於圖說補 n")


def g_bar(ax, df, p, ctx):
    need(p, "x", "y")
    x, y, g = p["x"], p["y"], p.get("group")
    err = p.get("error", "sd")
    ec = p.get("error_col")
    d = clean(df, [x, y, g, ec], ctx, p["id"], [y, ec])
    if ec:
        summary_check(d, [x, g], ec, p, ctx)
    xs = uniq(d[x], p.get("order"))
    gs = uniq(d[g], p.get("group_order")) if g else [None]
    w = .8 / len(gs)
    maxn, has_rep, allv = 0, False, []
    if len(gs) == 1 and p.get("sort"):
        xs = sorted(xs, key=lambda k: -d[d[x] == k][y].mean())
    for gi, gv in enumerate(gs):
        for xi, xv in enumerate(xs):
            m = d[x] == xv
            if g:
                m &= d[g] == gv
            v = d.loc[m, y].to_numpy()
            if not len(v):
                continue
            pos = xi + (gi - (len(gs) - 1) / 2) * w
            c = ctx.color(gv) if g else (ctx.color(xv) if p.get("color_by_x") else p.get("color") or ctx.pal[0])
            hatch = HATCH[ctx.idx(gv) % 6] if g and (p.get("hatch") or ctx.pal is PALETTES["mono"]) else ""
            ax.bar(pos, v.mean(), w * .9, color=c, alpha=.88, hatch=hatch, edgecolor="white" if hatch else "none", lw=0, zorder=2)
            n = len(v)
            maxn = max(maxn, n)
            e = float(d.loc[m, ec].iloc[0]) if ec else spread(v, err)
            if ec:
                ax.errorbar(pos, v.mean(), e, color=INK, lw=.8, capsize=2.5, capthick=.8, zorder=5)
            if n > 1:
                has_rep = True
                if np.isfinite(e):
                    ax.errorbar(pos, v.mean(), e, color=INK, lw=.8, capsize=1.8, capthick=.8, zorder=5)
                if n <= 30:
                    dots(ax, pos + jitter(n, w * .2), v, "#FFFFFF", ctx, 6, 1, 4)
                    ax.collections[-1].set_edgecolor(INK)
            if p.get("values"):
                ax.annotate(f"{v.mean():.{p.get('digits', 1)}f}", (pos, max(v.mean() + (e if np.isfinite(e) else 0), v.max() if n <= 30 else 0)),
                            xytext=(0, 1.5), textcoords="offset points", ha="center", va="bottom", fontsize=max(ctx.fs - .5, ctx.j["fmin"]))
            rec(ctx, p["id"], 組別=f"{xv}" + (f"｜{gv}" if g else ""), n=n, 平均=float(v.mean()),
                離散=p["_interval"] if ec else ERR_EN[err] if n > 1 else "—", 離散值=None if not np.isfinite(e) else float(e))
            allv.append(v)
    ax.set_xticks(range(len(xs)), [str(k) for k in xs])
    ax.axhline(0, color=INK, lw=.6)
    ax.margins(y=.08)
    lo, hi = ax.get_ylim()
    ax.set_ylim(min(0, lo) if min(v.min() for v in allv) < 0 else 0, hi)
    if has_rep:
        p["_err"] = err
    elif not ec:
        ctx.note("待確認", "無重複量測", f"子圖 {p['id']}：每組只有 1 筆，無法表示離散程度；若為彙整值請提供誤差欄或原始資料")
    if len(gs) == 1:
        run_tests(ax, {k: d[d[x] == k][y].to_numpy() for k in xs}, {str(k): i for i, k in enumerate(xs)}, p, ctx)
    return [("patch", gv) for gv in gs] if g else []


def g_stacked(ax, df, p, ctx):
    need(p, "x", "y", "group")
    x, y, g = p["x"], p["y"], p["group"]
    d = clean(df, [x, y, g], ctx, p["id"], [y])
    if (d[y] < 0).any():
        raise PlotError("堆疊長條圖不接受負值，因為各部分須可加總")
    if d.duplicated([x, g]).any():
        ctx.note("待確認", "重複列", f"子圖 {p['id']}：同一 {x}×{g} 有多筆，已加總；若為重複量測應先取平均")
    t = d.pivot_table(index=x, columns=g, values=y, aggfunc="sum", fill_value=0).reindex(uniq(d[x], p.get("order")))[uniq(d[g], p.get("group_order"))]
    if p.get("percent"):
        t = t.div(t.sum(axis=1), axis=0) * 100
    base = np.zeros(len(t))
    for gv in t.columns:
        v = t[gv].to_numpy()
        c = ctx.color(gv)
        ax.bar(range(len(t)), v, .72, bottom=base, color=c, edgecolor="white", lw=.7, zorder=2,
               hatch=HATCH[ctx.idx(gv) % 6] if ctx.pal is PALETTES["mono"] else "")
        lum = np.dot(to_rgb(c), [.299, .587, .114])
        for i, val in enumerate(v):
            if p.get("values") and val >= t.sum(axis=1).max() * .07:
                ax.text(i, base[i] + val / 2, f"{val:.{p.get('digits', 0)}f}", ha="center", va="center",
                        color="white" if lum < .55 else INK, fontsize=max(ctx.fs - .5, ctx.j["fmin"]), zorder=6)
        base += v
    ax.set_xticks(range(len(t)), [str(k) for k in t.index])
    ax.set_ylim(0, 100 if p.get("percent") else base.max() * 1.05)
    for k in t.index:
        rec(ctx, p["id"], 組別=str(k), **{str(c): float(t.loc[k, c]) for c in t.columns})
    return [("patch", gv) for gv in t.columns]


def g_line(ax, df, p, ctx):
    need(p, "x", "y")
    x, ys, g = p["x"], aslist(p["y"]), p.get("group")
    err = p.get("error", "sd")
    if g and len(ys) > 1:
        raise PlotError("line 不可同時指定 group 與多個 y 欄")
    ec = p.get("error_col")
    if ec and len(ys) > 1:
        raise PlotError("error_col 只能搭配單一 y 欄")
    d = clean(df, [x, g, ec] + ys, ctx, p["id"], ys + [ec] + ([x] if is_num(df[x]) else []) if x in df else ys)
    if ec:
        summary_check(d, [x, g], ec, p, ctx)
    if len(ys) > 1:
        d = d.melt(id_vars=[x], value_vars=ys, var_name="_s", value_name="_v")
        g, y = "_s", "_v"
    else:
        y = ys[0]
    num = is_num(d[x])
    cats = None if num else uniq(d[x], p.get("order"))
    if not num:
        try:
            dt = pd.to_datetime(d[x], format="mixed") if d[x].astype(str).str.contains(r"\d{4}[-/]\d", regex=True).all() else None
        except (ValueError, TypeError):
            dt = None
        if dt is not None:
            d[x], cats = dt, None
    gs = uniq(d[g], p.get("group_order")) if g else [None]
    if len(gs) > 4:
        ctx.note("建議", "線條過多", f"子圖 {p['id']}：{len(gs)} 條線，超過 4 條建議改分面或只強調重點線")
    rep = False
    ends = []
    for gv in gs:
        s = d[d[g] == gv] if g else d
        a = s.groupby(x, sort=cats is None)[y].agg(list)
        if cats is not None:
            a = a.reindex([k for k in cats if k in a.index])
        X = np.array([cats.index(k) for k in a.index]) if cats is not None else a.index.to_numpy()
        M = np.array([np.mean(v) for v in a])
        E = s.set_index(x)[ec].reindex(a.index).to_numpy(float) if ec else np.array([spread(v, err) for v in a])
        N = [len(v) for v in a]
        c = ctx.color(gv) if g else p.get("color") or ctx.pal[0]
        ax.plot(X, M, color=c, lw=ctx.lw, ls=ctx.dash(gv) if g else "-", marker=(ctx.marker(gv) if g else "o") if len(X) <= 30 else None,
                ms=3.4, mec="white", mew=.4, zorder=4, solid_capstyle="round")
        if ec or max(N) > 1 and err != "none":
            rep = not ec
            ok = np.isfinite(E)
            ax.fill_between(X[ok], (M - E)[ok], (M + E)[ok], color=c, alpha=.18, lw=0, zorder=2)
        ends.append((X[-1], M[-1], gv, c))
        rec(ctx, p["id"], 組別=str(gv if gv is not None else y), 點數=len(X), 每點n=f"{min(N)}–{max(N)}", 末值=float(M[-1]),
            離散=p["_interval"] if ec else ERR_EN[err] if max(N) > 1 else "—")
    if rep:
        p["_err"] = err
    if cats is not None:
        ax.set_xticks(range(len(cats)), [str(k) for k in cats])
        ctx.note("建議", "類別連線", f"子圖 {p['id']}：橫軸為類別，只有具先後順序時才適合連線")
    ax.margins(x=.03, y=.08)
    if p.get("direct") and g:
        ax.margins(x=.03)
        Y = sorted(ends, key=lambda e: e[1])
        lo, hi = ax.get_ylim()
        gap, last = (hi - lo) * .075, -np.inf
        for X_, y_, gv, c in Y:
            yy = max(y_, last + gap)
            last = yy
            ax.annotate(str(gv), (X_, y_), xytext=(1.015, (yy - lo) / (hi - lo)), textcoords="axes fraction", va="center", color=INK,
                        arrowprops=dict(arrowstyle="-", color=c, lw=.8, shrinkA=0, shrinkB=2))
        return []
    return [("line", gv) for gv in gs] if g else []


def g_scatter(ax, df, p, ctx):
    need(p, "x", "y")
    x, y, g, sz = p["x"], p["y"], p.get("group"), p.get("size")
    d = clean(df, [x, y, g, sz], ctx, p["id"], [x, y, sz])
    gs = uniq(d[g], p.get("group_order")) if g else [None]
    if sz and (d[sz] < 0).any():
        raise PlotError("氣泡大小欄不可為負值，因為面積代表數值")
    smax = d[sz].max() if sz else 1
    n = len(d)
    base = 14 if n < 200 else 7 if n < 3000 else 2
    if n > 5000:
        ctx.note("建議", "點數過多", f"子圖 {p['id']}：{n} 點，建議改用 density2d；點層已點陣化但未抽樣")
    for gv in gs:
        s = d[d[g] == gv] if g else d
        c = ctx.color(gv) if g else p.get("color") or ctx.pal[0]
        S = s[sz].to_numpy() / smax * 160 if sz else base
        ax.scatter(s[x], s[y], s=S, color=c, marker=ctx.marker(gv) if g and not sz else "o", alpha=.55 if sz else .72, edgecolors="white",
                   linewidths=.4, zorder=3, rasterized=n > 5000)
        fit = p.get("fit")
        if fit and len(s) >= 3:
            X, Y = s[x].to_numpy(float), s[y].to_numpy(float)
            deg = {"linear": 1, "quadratic": 2}.get(fit)
            if deg is None:
                raise PlotError("fit 只支援 linear、quadratic")
            k = np.polyfit(X, Y, deg)
            r = Y - np.polyval(k, X)
            dof = len(X) - deg - 1
            r2 = 1 - (r ** 2).sum() / ((Y - Y.mean()) ** 2).sum()
            xx = np.linspace(X.min(), X.max(), 120)
            ax.plot(xx, np.polyval(k, xx), color=c if g else INK, lw=ctx.lw, zorder=5)
            if dof > 0:
                V, G = np.vander(X, deg + 1), np.vander(xx, deg + 1)
                C = np.linalg.pinv(V.T @ V) * (r ** 2).sum() / dof
                se = np.sqrt(np.einsum("ij,jk,ik->i", G, C, G)) * stats.t.ppf(.975, dof)
                ax.fill_between(xx, np.polyval(k, xx) - se, np.polyval(k, xx) + se, color=c if g else INK, alpha=.13, lw=0, zorder=2)
                p["_band"] = True
            eq = " + ".join(f"{v:.4g}" + ("" if i == deg else "x" if deg - i == 1 else "x²") for i, v in enumerate(k)).replace("+ -", "− ")
            if not g:
                down = np.corrcoef(X, Y)[0, 1] < 0
                ax.text(.97 if down else .03, .97, neg(f"y = {eq}\nR² = {r2:.3f}, n = {len(X)}"), transform=ax.transAxes, va="top",
                        ha="right" if down else "left", zorder=6)
            rec(ctx, p["id"], 組別=str(gv or "全部"), n=len(X), 迴歸式=f"y = {eq}", R2=float(r2), 適用範圍=f"{X.min():.4g}–{X.max():.4g}")
        else:
            rec(ctx, p["id"], 組別=str(gv or "全部"), n=len(s))
    if sz:
        vals = [v for v in matplotlib.ticker.MaxNLocator(3).tick_values(d[sz].min(), smax) if d[sz].min() <= v <= smax and v > 0][:3] or [smax]
        h = [Line2D([], [], ls="", marker="o", color=MUTED, alpha=.55, ms=math.sqrt(v / smax * 160), label=f"{v:g}") for v in vals]
        ax.legend(handles=h, title=p.get("size_label") or sz, loc="center left", bbox_to_anchor=(1.01, .5), labelspacing=1.3, borderpad=.8)
    ax.margins(.08 if sz else .05)
    return [("marker", gv) for gv in gs] if g else []


def _groups(df, p, ctx):
    need(p, "y")
    x, ys = p.get("x"), aslist(p["y"])
    if x:
        y = ys[0]
        d = clean(df, [x, y], ctx, p["id"], [y])
        return {k: d.loc[d[x] == k, y].to_numpy(float) for k in uniq(d[x], p.get("order"))}
    out = {}
    for c in ys:
        out[c] = clean(df, [c], ctx, p["id"], [c])[c].to_numpy(float)
    return out


def _dist(ax, df, p, ctx, kind):
    G = _groups(df, p, ctx)
    small = [str(k) for k, v in G.items() if len(v) < (20 if kind in ("violin", "raincloud") else 5)]
    if small:
        ctx.note("待確認", "樣本數偏少", f"子圖 {p['id']}：{'、'.join(small)} 樣本數少，" +
                 ("密度形狀不可靠，建議改 strip 或 box" if kind in ("violin", "raincloud") else "只適合呈現原始點，不宜解讀分布或四分位數" if kind == "strip" else "四分位數不穩定，建議改 strip"))
    many = len(G) > len(ctx.pal) or bool(p.get("color"))
    for i, (k, v) in enumerate(G.items()):
        c = (p.get("color") or ctx.pal[0]) if many else ctx.color(k)
        n = len(v)
        if kind in ("violin", "raincloud") and n > 2 and np.ptp(v) > 0:
            yy = np.linspace(v.min(), v.max(), 200)
            f = stats.gaussian_kde(v)(yy)
            f = f / f.max() * .38
            ax.fill_betweenx(yy, i + (.06 if kind == "raincloud" else -f), i + (.06 + f if kind == "raincloud" else f), color=c, alpha=.35, lw=0, zorder=1)
            ax.plot(i + (.06 if kind == "raincloud" else 0) + f, yy, color=c, lw=.7)
            if kind == "violin":
                ax.plot(i - f, yy, color=c, lw=.7)
        if kind in ("box", "raincloud", "violin") and n >= 5:
            w = {"box": .5, "raincloud": .1, "violin": .1}[kind]
            ax.boxplot(v, positions=[i], widths=w, showfliers=False, patch_artist=True, manage_ticks=False,
                       boxprops=dict(facecolor=(*to_rgb(c), .28) if kind == "box" else "white", edgecolor=c if kind == "box" else INK, lw=.8),
                       medianprops=dict(color=INK, lw=1.2), whiskerprops=dict(color=c if kind == "box" else INK, lw=.8),
                       capprops=dict(color=c, lw=.8 if kind == "box" else 0), zorder=3)
        if kind == "strip" or n < 5:
            ax.plot([i - .22, i + .22], [np.median(v)] * 2, color=INK, lw=1.3, zorder=3)
        off = -.2 if kind == "raincloud" else 0
        jw = {"box": .14, "strip": .16, "violin": .05, "raincloud": .07}[kind]
        if n <= 2000 and not (kind == "violin" and n > 20):
            dots(ax, i + off + jitter(n, jw), v, c, ctx, 9 if n < 60 else 4, .8 if n < 60 else .4)
        rec(ctx, p["id"], 組別=str(k), n=n, 中位數=float(np.median(v)), Q1=float(np.percentile(v, 25)), Q3=float(np.percentile(v, 75)),
            平均=float(v.mean()), SD=float(v.std(ddof=1)) if n > 1 else None)
    ax.set_xticks(range(len(G)), [f"{k}\n(n={len(v)})" for k, v in G.items()])
    ax.set_xlim(-.6, len(G) - .4)
    p["_n_on_axis"] = True
    run_tests(ax, G, {str(k): i for i, k in enumerate(G)}, p, ctx)
    return []


def g_box(ax, df, p, ctx): return _dist(ax, df, p, ctx, "box")
def g_strip(ax, df, p, ctx): return _dist(ax, df, p, ctx, "strip")
def g_violin(ax, df, p, ctx): return _dist(ax, df, p, ctx, "violin")
def g_raincloud(ax, df, p, ctx): return _dist(ax, df, p, ctx, "raincloud")


def g_ridge(ax, df, p, ctx):
    G = _groups(df, p, ctx)
    allv = np.concatenate(list(G.values()))
    pad = np.ptp(allv) * .08
    xx = np.linspace(allv.min() - pad, allv.max() + pad, 300)
    many = len(G) > len(ctx.pal)
    cm = ctx.seq()
    F = {k: stats.gaussian_kde(v)(xx) for k, v in G.items() if len(v) > 2 and np.ptp(v) > 0}
    if len(F) < len(G):
        raise PlotError("ridge 每組至少需 3 筆且不可全為同值")
    top = max(f.max() for f in F.values())
    m = len(G)
    for i, (k, v) in enumerate(G.items()):
        b = m - 1 - i
        c = cm(.35 + .55 * i / max(m - 1, 1)) if many or p.get("ordered") else ctx.color(k)
        ax.fill_between(xx, b, b + F[k] / top * 1.5, color=c, alpha=.6, lw=0, zorder=i + 2)
        ax.plot(xx, b + F[k] / top * 1.5, color="white", lw=1.4, zorder=i + 2)
        ax.plot(xx, b + F[k] / top * 1.5, color=c, lw=.7, zorder=i + 2)
        md = np.median(v)
        ax.plot([md, md], [b, b + np.interp(md, xx, F[k]) / top * 1.5], color=INK, lw=.8, zorder=i + 2)
        rec(ctx, p["id"], 組別=str(k), n=len(v), 中位數=float(md))
        if len(v) < 20:
            ctx.note("待確認", "樣本數偏少", f"子圖 {p['id']}：{k} 僅 {len(v)} 筆，密度形狀不可靠")
    ax.set_yticks(range(m), [f"{k} (n={len(v)})" for k, v in reversed(list(G.items()))])
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    p["_n_on_axis"] = p["_swap"] = True
    return []


def g_hist(ax, df, p, ctx):
    G = _groups(df, p, ctx) if not p.get("group") else _groups(df, {**p, "x": p["group"]}, ctx)
    allv = np.concatenate(list(G.values()))
    bins = np.histogram_bin_edges(allv, bins=int(p["bins"]) if p.get("bins") else "fd")
    if len(bins) > 80:
        bins = np.histogram_bin_edges(allv, bins=40)
    for k, v in G.items():
        c = ctx.color(k) if len(G) > 1 else p.get("color") or ctx.pal[0]
        dens = len(G) > 1
        ax.hist(v, bins=bins, density=dens, color=c, alpha=.45 if dens else .8, edgecolor="white", lw=.5, zorder=2)
        if dens:
            ax.hist(v, bins=bins, density=True, histtype="step", color=c, lw=1, zorder=3)
        if p.get("normal"):
            xx = np.linspace(bins[0], bins[-1], 200)
            ax.plot(xx, stats.norm.pdf(xx, v.mean(), v.std(ddof=1)) * (1 if dens else len(v) * (bins[1] - bins[0])), color=INK if not dens else c, lw=ctx.lw, zorder=4)
        rec(ctx, p["id"], 組別=str(k), n=len(v), 平均=float(v.mean()), SD=float(v.std(ddof=1)), 組距=float(bins[1] - bins[0]), 組數=len(bins) - 1)
    for r in aslist(p.get("refs")):
        ax.axvline(float(r), color=MUTED, lw=.8, ls="--", zorder=5)
    p.setdefault("xlabel", aslist(p["y"])[0])
    p["ylabel"] = p.get("ylabel") if p.get("ylabel") and p.get("ylabel") != aslist(p["y"])[0] else (ctx.t("機率密度", "Density") if len(G) > 1 else ctx.t("次數", "Count"))
    p["_n"] = len(allv)
    return [("patch", k) for k in G] if len(G) > 1 else []


def _cells(ax, M, ctx, cmap, norm, digits, show):
    im = ax.imshow(M, cmap=cmap, norm=norm, aspect="auto", interpolation="nearest")
    if show:
        for i in range(M.shape[0]):
            for j in range(M.shape[1]):
                if np.isfinite(M[i, j]):
                    lum = np.dot(cmap(norm(M[i, j]))[:3], [.299, .587, .114])
                    ax.text(j, i, neg(f"{M[i, j]:.{digits}f}"), ha="center", va="center", color="white" if lum < .55 else INK,
                            fontsize=max(ctx.fs - .5, ctx.j["fmin"]))
    ax.set_xticks(np.arange(-.5, M.shape[1]), minor=True)
    ax.set_yticks(np.arange(-.5, M.shape[0]), minor=True)
    ax.grid(which="minor", color="white", lw=.7)
    ax.tick_params(which="both", length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    return im


def _cbar(ax, im, label, ctx):
    cb = ax.figure.colorbar(im, ax=ax, fraction=.05, pad=.02, aspect=22)
    cb.outline.set_visible(False)
    cb.ax.tick_params(width=.5, length=2, labelsize=ctx.fs)
    if im.norm.vmax - im.norm.vmin <= 8 and float(im.norm.vmax).is_integer() and float(im.norm.vmin).is_integer() and im.norm.vmax > 1.5:
        cb.ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    cb.set_label(label, fontsize=ctx.fs)


def g_heatmap(ax, df, p, ctx):
    need(p, "x")
    if p.get("group") and p.get("y"):      # 長格式 x × group → y
        d = clean(df, [p["x"], p["group"], p["y"]], ctx, p["id"], [p["y"]])
        if d.duplicated([p["x"], p["group"]]).any():
            ctx.note("待確認", "重複列", f"子圖 {p['id']}：同一格有多筆，已取平均")
        t = d.pivot_table(index=p["group"], columns=p["x"], values=p["y"], aggfunc="mean").reindex(index=uniq(d[p["group"]]), columns=uniq(d[p["x"]]))
    else:                                    # 寬格式：x 為列名欄，y 為多個數值欄
        cols = aslist(p.get("y")) or [c for c in df.columns if c != p["x"] and is_num(df[c])]
        t = df.set_index(p["x"])[cols].apply(pd.to_numeric, errors="coerce")
    M = t.to_numpy(float)
    if np.isnan(M).any():
        ctx.note("待確認", "空格", f"子圖 {p['id']}：熱圖有 {int(np.isnan(M).sum())} 格無資料，留白未補值")
    if p.get("zscore"):
        M = (M - np.nanmean(M, 1, keepdims=True)) / np.nanstd(M, 1, ddof=1, keepdims=True)
    if p.get("center") is not None or p.get("zscore"):
        c0 = float(p.get("center") or 0)
        a = np.nanmax(np.abs(M - c0)) or 1
        cmap, norm = LinearSegmentedColormap.from_list("div", DIV), TwoSlopeNorm(c0, c0 - a, c0 + a)
    else:
        if np.nanmin(M) < 0 < np.nanmax(M):
            ctx.note("待確認", "發散色階", f"子圖 {p['id']}：資料跨越 0；若 0 有意義請指定 center=0 改用發散色階")
        cmap, norm = ctx.seq(p.get("cmap")), plt.Normalize(p.get("vmin", np.nanmin(M)), p.get("vmax", np.nanmax(M)))
    show = p.get("values", M.size <= 80)
    im = _cells(ax, M, ctx, cmap, norm, p.get("digits", 1), show)
    ax.set_xticks(range(M.shape[1]), [str(c) for c in t.columns])
    ax.set_yticks(range(M.shape[0]), [str(c) for c in t.index])
    _cbar(ax, im, ("Z-score" if p.get("zscore") else p.get("value_label") or (p["y"] if p.get("group") else "")), ctx)
    if not (p.get("group") and p.get("y")):
        p.setdefault("xlabel", "")
        p.setdefault("ylabel", p["x"])
        if p["xlabel"] == p["x"]:
            p["xlabel"] = ""
        if isinstance(p["ylabel"], str) and p["ylabel"] in (",".join(cols), p.get("y")):
            p["ylabel"] = p["x"]
    else:
        p["ylabel"] = p.get("ylabel") if p.get("ylabel") not in (None, p["y"]) else p["group"]
    rec(ctx, p["id"], 列數=M.shape[0], 欄數=M.shape[1], 最小=float(np.nanmin(M)), 最大=float(np.nanmax(M)))
    return []


def g_corr(ax, df, p, ctx):
    cols = aslist(p.get("y")) or [c for c in df.columns if is_num(df[c])]
    if len(cols) < 2:
        raise PlotError("corr 至少需 2 個數值欄")
    d = clean(df, cols, ctx, p["id"], cols)
    meth = p.get("method", "pearson")
    M = d.corr(method=meth).to_numpy().copy()
    if not p.get("full"):
        M[np.triu_indices(len(cols), 1)] = np.nan
    im = _cells(ax, M, ctx, LinearSegmentedColormap.from_list("div", DIV), TwoSlopeNorm(0, -1, 1), 2, len(cols) <= 12)
    ax.set_xticks(range(len(cols)), cols)
    ax.set_yticks(range(len(cols)), cols)
    _cbar(ax, im, f"{'Pearson' if meth == 'pearson' else 'Spearman'} {'r' if meth == 'pearson' else 'ρ'}", ctx)
    p["xlabel"] = p["ylabel"] = ""
    p["_n"] = len(d)
    rec(ctx, p["id"], n=len(d), 方法=meth, 變數=len(cols))
    return []


def g_forest(ax, df, p, ctx):
    need(p, "x", "y", "low", "high")
    lab, y, lo, hi = p["x"], p["y"], p["low"], p["high"]
    d = clean(df, [lab, y, lo, hi, p.get("group")], ctx, p["id"], [y, lo, hi])
    if ((d[lo] > d[y]) | (d[hi] < d[y])).any():
        raise PlotError("區間下限須 ≤ 估計值 ≤ 上限，請核對 low／high 欄")
    if p.get("sort"):
        d = d.sort_values(y, ascending=False)
    g = p.get("group")
    Y = np.arange(len(d))[::-1]
    for yy, (_, r) in zip(Y, d.iterrows()):
        c = ctx.color(r[g]) if g else p.get("color") or ctx.pal[0]
        ax.plot([r[lo], r[hi]], [yy, yy], color=c, lw=1.1, zorder=2)
        ax.scatter(r[y], yy, s=22, color=c, marker=ctx.marker(r[g]) if g else "s", zorder=3, edgecolors="white", linewidths=.4)
        rec(ctx, p["id"], 項目=str(r[lab]), 估計=float(r[y]), 下限=float(r[lo]), 上限=float(r[hi]))
    ref = p.get("refs")
    if ref is None:
        ctx.note("待確認", "參考線", f"子圖 {p['id']}：未指定無效應參考值（差值通常為 0、比值為 1），故未畫參考線")
    for r in aslist(ref):
        ax.axvline(float(r), color=MUTED, lw=.8, ls="--", zorder=1)
    ax.set_yticks(Y, d[lab].astype(str))
    ax.set_ylim(-.6, len(d) - .4)
    p["_swap"] = True
    p["_interval"] = p.get("interval_label")
    if not p["_interval"]:
        ctx.note("須修正", "區間定義", f"子圖 {p['id']}：請以 interval_label 說明區間種類（如 95% CI）")
    return [("marker", k) for k in uniq(d[g])] if g else []


def g_paired(ax, df, p, ctx):
    need(p, "x", "y", "subject")
    x, y, s = p["x"], p["y"], p["subject"]
    d = clean(df, [x, y, s], ctx, p["id"], [y])
    if d.duplicated([x, s]).any():
        raise PlotError("同一受測體在同一條件有多筆，無法配對；請先說明如何彙整")
    xs = uniq(d[x], p.get("order"))
    W = d.pivot(index=s, columns=x, values=y)[xs]
    full = W.dropna()
    if len(full) < len(W):
        ctx.note("待確認", "配對不全", f"子圖 {p['id']}：{len(W) - len(full)} 個受測體缺條件，未列入配對")
    for _, r in full.iterrows():
        ax.plot(range(len(xs)), r, color="#B5B5B5", lw=.6, zorder=1)
    for i, k in enumerate(xs):
        dots(ax, np.full(len(full), i), full[k], ctx.color(k), ctx, 14)
    ax.plot(range(len(xs)), full.mean(), color=INK, lw=1.8, marker="D", ms=4, zorder=6)
    ax.set_xticks(range(len(xs)), [str(k) for k in xs])
    ax.set_xlim(-.4, len(xs) - .6)
    ax.margins(y=.1)
    if len(xs) == 2:
        df_ = (full[xs[1]] - full[xs[0]]).to_numpy()
        ci = spread(df_, "ci95")
        rec(ctx, p["id"], n對數=len(df_), 平均差=float(df_.mean()), CI95=f"[{df_.mean() - ci:.4g}, {df_.mean() + ci:.4g}]")
        txt = ctx.t("平均差", "Mean diff.") + f" {df_.mean():.3g} (95% CI {df_.mean() - ci:.3g}, {df_.mean() + ci:.3g})"
        if p.get("test"):
            fn = {"paired_t": lambda: stats.ttest_1samp(df_, 0).pvalue, "wilcoxon": lambda: stats.wilcoxon(df_).pvalue}.get(p["test"])
            if fn is None:
                raise PlotError("paired 的 test 只支援 paired_t、wilcoxon")
            q = fn()
            ctx.stats[-1].update(檢定=p["test"], p=float(q))
            txt += "\n" + pval(q)
        lo, hi = ax.get_ylim()
        ax.set_ylim(lo, hi + (hi - lo) * .2)
        ax.text(.5, .985, neg(txt), transform=ax.transAxes, ha="center", va="top")
    p["_n"] = len(full)
    p["_mean_line"] = True
    return []


def _equal(ax, v):
    lo, hi = np.min(v), np.max(v)
    m = (hi - lo) * .05
    ax.set_xlim(lo - m, hi + m)
    ax.set_ylim(lo - m, hi + m)
    ax.set_box_aspect(1)
    loc = matplotlib.ticker.MaxNLocator(5)
    ax.xaxis.set_major_locator(loc)
    ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(5))


def g_parity(ax, df, p, ctx):
    need(p, "x", "y")
    x, y, g = p["x"], p["y"], p.get("group")
    d = clean(df, [x, y, g], ctx, p["id"], [x, y])
    gs = uniq(d[g]) if g else [None]
    for gv in gs:
        s = d[d[g] == gv] if g else d
        c = ctx.color(gv) if g else p.get("color") or ctx.pal[0]
        ax.scatter(s[x], s[y], s=13, color=c, marker=ctx.marker(gv) if g else "o", alpha=.72, edgecolors="white", linewidths=.4, zorder=3)
        e = (s[y] - s[x]).to_numpy(float)
        r2 = 1 - (e ** 2).sum() / ((s[x] - s[x].mean()) ** 2).sum()
        rec(ctx, p["id"], 組別=str(gv or "全部"), n=len(s), R2=float(r2), RMSE=float(np.sqrt((e ** 2).mean())), MAE=float(np.abs(e).mean()), 偏差=float(e.mean()))
    v = np.r_[d[x], d[y]].astype(float)
    _equal(ax, v)
    L = np.array(ax.get_xlim())
    ax.plot(L, L, color=INK, lw=.8, ls="--", zorder=2)
    tol = p.get("tolerance")
    if tol:
        t = float(tol) / 100
        ax.fill_between(L, L * (1 - t), L * (1 + t), color=MUTED, alpha=.1, lw=0, zorder=1)
        inside = ((d[y] - d[x]).abs() <= d[x].abs() * t).mean() * 100
        rec(ctx, p["id"], 項目=f"±{tol}% 內比例", 值=f"{inside:.1f}%")
    if not g:
        s = ctx.stats[-2 if tol else -1]
        ax.text(.04, .96, f"R² = {s['R2']:.3f}\nRMSE = {s['RMSE']:.3g}\nMAE = {s['MAE']:.3g}\nn = {s['n']}", transform=ax.transAxes, va="top")
    return [("marker", k) for k in gs] if g else []


def g_agreement(ax, df, p, ctx):
    need(p, "x", "y")
    d = clean(df, [p["x"], p["y"]], ctx, p["id"], [p["x"], p["y"]])
    m, e = (d[p["x"]] + d[p["y"]]) / 2, d[p["y"]] - d[p["x"]]
    b, sd = e.mean(), e.std(ddof=1)
    dots(ax, m, e, p.get("color") or ctx.pal[0], ctx, 13)
    for v, n, ls in ((b, ctx.t("平均差", "Bias"), "-"), (b + 1.96 * sd, "+1.96 SD", "--"), (b - 1.96 * sd, "−1.96 SD", "--")):
        ax.axhline(v, color=INK if ls == "-" else MUTED, lw=.9, ls=ls)
        ax.annotate(neg(f"{n}\n{v:.3g}"), (1.01, v), xycoords=("axes fraction", "data"), va="center", fontsize=ctx.fs)
    ax.margins(y=.12)
    if p.get("xlabel") in (None, p["x"]):
        p["xlabel"] = ctx.t("兩法平均", "Mean of two methods")
    if p.get("ylabel") in (None, p["y"]):
        p["ylabel"] = ctx.t("差值", "Difference") + f" ({p['y']} − {p['x']})"
    rec(ctx, p["id"], n=len(d), 平均差=float(b), 一致界限=f"[{b - 1.96 * sd:.4g}, {b + 1.96 * sd:.4g}]")
    p["_n"] = len(d)
    return []


def g_pca(ax, df, p, ctx):
    cols = aslist(p.get("y")) or [c for c in df.columns if is_num(df[c]) and c != p.get("group")]
    g = p.get("group")
    d = clean(df, cols + [g], ctx, p["id"], cols)
    Z = d[cols].to_numpy(float)
    if (Z.std(0) == 0).any():
        raise PlotError("PCA 欄位有常數欄，請移除")
    Z = (Z - Z.mean(0)) / Z.std(0, ddof=1)
    U, S, Vt = np.linalg.svd(Z, full_matrices=False)
    for i in range(2):                       # 固定正負號，使重畫結果一致
        if Vt[i][np.abs(Vt[i]).argmax()] < 0:
            Vt[i] *= -1
            U[:, i] *= -1
    T, ev = U * S, S ** 2 / (S ** 2).sum() * 100
    gs = uniq(d[g]) if g else [None]
    for gv in gs:
        q = T[(d[g] == gv).to_numpy()] if g else T
        c = ctx.color(gv) if g else ctx.pal[0]
        ax.scatter(q[:, 0], q[:, 1], s=13, color=c, marker=ctx.marker(gv) if g else "o", alpha=.75, edgecolors="white", linewidths=.4, zorder=3)
        if g and len(q) > 3:
            w, v = np.linalg.eigh(np.cov(q[:, :2].T))
            r = np.sqrt(stats.chi2.ppf(.95, 2) * w)
            ax.add_patch(Ellipse(q[:, :2].mean(0), 2 * r[1], 2 * r[0], angle=np.degrees(np.arctan2(v[1, 1], v[0, 1])), fc=(*to_rgb(c), .08), ec=c, lw=.8, zorder=2))
    if p.get("loadings"):
        k = min(np.abs(T[:, i]).max() / np.abs(Vt[i]).max() for i in (0, 1)) * .85
        for i, n in enumerate(cols):
            ax.annotate("", (Vt[0, i] * k, Vt[1, i] * k), (0, 0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=.7, mutation_scale=6))
            ax.annotate(n, (Vt[0, i] * k, Vt[1, i] * k), xytext=(3 if Vt[0, i] >= 0 else -3, 4 if Vt[1, i] >= 0 else -4), textcoords="offset points",
                        ha="left" if Vt[0, i] >= 0 else "right", va="bottom" if Vt[1, i] >= 0 else "top", zorder=7,
                        bbox=dict(fc="white", ec="none", alpha=.75, pad=.4))
    ax.axhline(0, color=GRID, lw=.6, zorder=0)
    ax.axvline(0, color=GRID, lw=.6, zorder=0)
    ax.autoscale_view()
    ax.margins(.1)
    p["xlabel"], p["ylabel"] = f"PC1 ({ev[0]:.1f}%)", f"PC2 ({ev[1]:.1f}%)"
    p["_ellipse"] = bool(g)
    p["_n"] = len(d)
    rec(ctx, p["id"], n=len(d), 變數=len(cols), PC1=f"{ev[0]:.1f}%", PC2=f"{ev[1]:.1f}%", 前處理="各欄標準化")
    return [("marker", k) for k in gs] if g else []


def g_density2d(ax, df, p, ctx):
    need(p, "x", "y")
    d = clean(df, [p["x"], p["y"]], ctx, p["id"], [p["x"], p["y"]])
    hb = ax.hexbin(d[p["x"]], d[p["y"]], gridsize=int(p.get("bins") or 32), cmap=LinearSegmentedColormap.from_list("hx", ctx.seq(p.get("cmap"))(np.linspace(.22, 1, 64))), mincnt=1, linewidths=0)
    _cbar(ax, hb, ctx.t("每格點數", "Count"), ctx)
    p["_n"] = len(d)
    rec(ctx, p["id"], n=len(d))
    return []


def g_roc(ax, df, p, ctx):
    need(p, "x", "y")
    t, ys = p["x"], aslist(p["y"])
    d = clean(df, [t] + ys, ctx, p["id"], [t] + ys)
    if set(d[t].unique()) != {0, 1}:
        raise PlotError("roc 的 x 欄須為 0／1 真值")
    for m in ys:
        s = d.sort_values(m, ascending=False)
        last = np.r_[s[m].to_numpy()[1:] != s[m].to_numpy()[:-1], True]
        tp, fp = np.cumsum(s[t] == 1).to_numpy()[last], np.cumsum(s[t] == 0).to_numpy()[last]
        tpr, fpr = np.r_[0, tp / tp[-1]], np.r_[0, fp / fp[-1]]
        auc = float(((fpr[1:] - fpr[:-1]) * (tpr[1:] + tpr[:-1]) / 2).sum())
        ax.plot(fpr, tpr, color=ctx.color(m), ls=ctx.dash(m), lw=ctx.lw, label=f"{m} (AUC {auc:.3f})", zorder=3)
        rec(ctx, p["id"], 模型=m, AUC=auc, 正例=int(tp[-1]), 負例=int(fp[-1]))
    ax.plot([0, 1], [0, 1], color=MUTED, lw=.7, ls=":", zorder=1)
    ax.set_xlim(-.01, 1.01)
    ax.set_ylim(-.01, 1.01)
    ax.set_box_aspect(1)
    ax.legend(loc="lower right")
    p["xlabel"], p["ylabel"] = ctx.t("偽陽性率", "False positive rate"), ctx.t("真陽性率", "True positive rate")
    return []


def g_confusion(ax, df, p, ctx):
    need(p, "x", "y")
    d = clean(df, [p["x"], p["y"]], ctx, p["id"])
    k = uniq(pd.concat([d[p["x"]], d[p["y"]]]), p.get("order"))
    M = pd.crosstab(d[p["x"]], d[p["y"]]).reindex(index=k, columns=k, fill_value=0).to_numpy(float)
    R = M / np.maximum(M.sum(1, keepdims=True), 1) * 100
    cm, nm = ctx.seq(p.get("cmap")), plt.Normalize(0, 100)
    im = _cells(ax, R, ctx, cm, nm, 0, False)
    for i in range(len(k)):
        for j in range(len(k)):
            ax.text(j, i, f"{int(M[i, j])}\n({R[i, j]:.0f}%)", ha="center", va="center", color="white" if np.dot(cm(nm(R[i, j]))[:3], [.299, .587, .114]) < .55 else INK)
    ax.set_xticks(range(len(k)), [str(v) for v in k])
    ax.set_yticks(range(len(k)), [str(v) for v in k])
    _cbar(ax, im, ctx.t("各實際類別百分比 (%)", "Row percent (%)"), ctx)
    p["xlabel"] = p.get("xlabel") if p.get("xlabel") not in (None, p["x"]) else ctx.t("預測類別", "Predicted")
    p["ylabel"] = p.get("ylabel") if p.get("ylabel") not in (None, p["y"]) else ctx.t("實際類別", "Actual")
    rec(ctx, p["id"], n=int(M.sum()), 整體正確率=f"{np.trace(M) / M.sum() * 100:.1f}%")
    p["_n"] = int(M.sum())
    return []


def g_volcano(ax, df, p, ctx):
    need(p, "x", "y")
    x, y, lab = p["x"], p["y"], p.get("label")
    d = clean(df, [x, y, lab], ctx, p["id"], [x, y])
    if (d[y] <= 0).any() or (d[y] > 1).any():
        raise PlotError("volcano 的 y 欄須為 0–1 之（校正後）p 值，且不得為 0")
    fc, a = float(p.get("fc") or 1), float(p.get("alpha") or .05)
    L = -np.log10(d[y])
    up, dn = (d[x] >= fc) & (d[y] < a), (d[x] <= -fc) & (d[y] < a)
    for m, c, al in ((~(up | dn), "#A8A8A8", .4), (dn, ctx.pal[0], .8), (up, ctx.pal[1], .8)):
        ax.scatter(d.loc[m, x], L[m], s=6, color=c, alpha=al, lw=0, zorder=2, rasterized=len(d) > 20000)
    ax.axhline(-math.log10(a), color=MUTED, lw=.6, ls="--")
    for v in (fc, -fc):
        ax.axvline(v, color=MUTED, lw=.6, ls="--")
    if lab:
        for i in d[up | dn].sort_values(y).index[:int(p.get("top") or 6)]:
            ax.annotate(str(d.loc[i, lab]), (d.loc[i, x], L[i]), xytext=(3, 2), textcoords="offset points")
    r = d[x].abs().max() * 1.1
    ax.set_xlim(-r, r)
    if p.get("ylabel") in (None, y):
        p["ylabel"] = f"−log10({y})"
    rec(ctx, p["id"], n=len(d), 上升=int(up.sum()), 下降=int(dn.sum()), 門檻=f"|x| ≥ {fc:g}, p < {a:g}")
    p["_n"] = len(d)
    return []


def g_radar(ax, df, p, ctx):
    need(p, "x", "y")
    x, ys = p["x"], aslist(p["y"])
    d = clean(df, [x] + ys, ctx, p["id"], ys)
    if len(d) > 4:
        ctx.note("建議", "雷達圖過多", f"子圖 {p['id']}：{len(d)} 組會互相遮蓋，建議改點圖或熱圖")
    if len(ys) < 3:
        raise PlotError("radar 至少需 3 個指標")
    if not p.get("same_scale"):
        ctx.note("待確認", "尺度", f"子圖 {p['id']}：雷達圖各軸須為同一尺度；本程式不自動正規化，請確認後加 same_scale")
    th = np.linspace(0, 2 * np.pi, len(ys), endpoint=False)
    for _, r in d.iterrows():
        v = r[ys].to_numpy(float)
        ax.plot(np.r_[th, th[0]], np.r_[v, v[0]], color=ctx.color(r[x]), ls=ctx.dash(r[x]), marker=ctx.marker(r[x]), ms=3, lw=ctx.lw)
        ax.fill(th, v, color=ctx.color(r[x]), alpha=.08)
    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)
    ax.set_xticks(th, ys)
    ax.set_ylim(0, None)
    ax.grid(color=GRID, lw=.5)
    ax.spines["polar"].set_color(GRID)
    p["xlabel"] = p["ylabel"] = ""
    return [("line", k) for k in d[x]]


# ───────────────────────── 三角圖、等高線與三維圖 ─────────────────────────
S3 = math.sqrt(3) / 2
DIM3 = ("surface", "scatter3d", "pca3d", "waterfall3d", "bar3d", "dist3d", "kde3d", "hist3d")


def _tri(xy):
    """先把兩軸化為 0–1 再做 Delaunay，避免量級不同產生狹長三角形。"""
    from matplotlib.tri import Triangulation, TriAnalyzer
    xy = np.asarray(xy, float)
    s = np.ptp(xy, 0)
    if len(xy) < 4 or (s == 0).any():
        raise PlotError("點數不足或共線，無法構成平面（至少 4 個不共線位置）")
    u = (xy - xy.min(0)) / s
    from scipy.spatial import Delaunay, QhullError
    try:
        t = Triangulation(u[:, 0], u[:, 1], Delaunay(u).simplices)
    except QhullError:
        raise PlotError("各點共線，無法構成平面")
    m = TriAnalyzer(t).get_flat_tri_mask(.005)
    return Triangulation(xy[:, 0], xy[:, 1], t.triangles[~m])


def quad_terms(x, y):
    return np.c_[np.ones(len(x)), x, y, x * x, x * y, y * y]


def scheffe_terms(a, b, c):
    return np.c_[a, b, c, a * b, a * c, b * c]


def _lsq(X, z, names, ctx, pid, label):
    """最小平方配適；回傳係數並記錄 R²、調整 R²、RMSE。"""
    n, k = X.shape
    if n < k + 1 or np.linalg.matrix_rank(X) < k:
        raise PlotError(f"模型有 {k} 個係數，目前 {n} 個位置或其分布不足以估計；請補點或移除 fit")
    b = np.linalg.lstsq(X, z, rcond=None)[0]
    r = z - X @ b
    sst = ((z - z.mean()) ** 2).sum()
    if sst == 0:
        raise PlotError("數值全部相同，無法配適")
    r2 = 1 - (r ** 2).sum() / sst
    adj = 1 - (1 - r2) * (n - 1) / (n - k)
    rec(ctx, pid, n=n, 模型=label, **{"係數": {m: float(v) for m, v in zip(names, b)}}, R2=float(r2), 調整R2=float(adj), RMSE=float(np.sqrt((r ** 2).sum() / (n - k))))
    if n - k < 5:
        ctx.note("待確認", "自由度偏少", f"子圖 {pid}：{n} 點配 {k} 個係數，殘差自由度僅 {n - k}，R² 容易虛高")
    if adj < .5:
        ctx.note("待確認", "模型解釋力", f"子圖 {pid}：調整 R² = {adj:.2f}，曲面形狀不宜作為主要結論")
    return b, r2, adj


def _surface_field(xy, z, ctx, p, fit_fn=None):
    """回傳加密後之三角網與數值；一律限制在資料凸包內，不外推。"""
    from matplotlib.tri import UniformTriRefiner, LinearTriInterpolator
    q = pd.DataFrame({"x": xy[:, 0], "y": xy[:, 1], "z": z}).round({"x": 10, "y": 10}).groupby(["x", "y"], as_index=False)["z"].mean()
    if len(q) < len(z):
        ctx.note("待確認", "重複位置", f"子圖 {p['id']}：{len(z)} 筆落在 {len(q)} 個位置，底圖內插時取平均；配適仍用全部資料")
    t = _tri(q[["x", "y"]])
    sub = next(k for k in range(6) if len(t.triangles) * 4 ** k > 2500 or k == 5)
    T, Z = UniformTriRefiner(t).refine_field(q["z"].to_numpy(), LinearTriInterpolator(t, q["z"].to_numpy()), subdiv=sub)
    if fit_fn is not None:
        Z = fit_fn(np.asarray(T.x), np.asarray(T.y))
    else:
        ctx.note("待確認", "內插", f"子圖 {p['id']}：量測點之間為線性內插，非實測值；請於圖說註明")
        rec(ctx, p["id"], n=len(z), 方法="線性內插", 最小=float(np.min(z)), 最大=float(np.max(z)))
    p["_field"] = "fit" if fit_fn is not None else "interp"
    return T, np.ma.filled(np.ma.asarray(Z, float), np.nan)


def _xyz_field(df, p, ctx):
    need(p, "x", "y", "z")
    d = clean(df, [p["x"], p["y"], p["z"]], ctx, p["id"], [p["x"], p["y"], p["z"]])
    xy, z = d[[p["x"], p["y"]]].to_numpy(float), d[p["z"]].to_numpy(float)
    fn = None
    if p.get("fit"):
        if p["fit"] not in ("linear", "quadratic"):
            raise PlotError("曲面與等高線的 fit 只支援 linear、quadratic")
        m, s = xy.mean(0), xy.std(0)
        if (s == 0).any():
            raise PlotError("x 或 y 為常數，無法配適曲面")
        u = (xy - m) / s                      # 標準化後配適，避免數值病態
        q = 3 if p["fit"] == "linear" else 6
        b, r2, _ = _lsq(quad_terms(*u.T)[:, :q], z, ["1", "u", "v", "u²", "uv", "v²"][:q], ctx, p["id"], f"{'線性迴歸平面' if q == 3 else '二次反應曲面'}；u、v 為標準化後之 {p['x']}、{p['y']}")
        ctx.stats[-1]["標準化"] = {p["x"]: [float(m[0]), float(s[0])], p["y"]: [float(m[1]), float(s[1])]}
        fn = lambda X, Y: quad_terms((X - m[0]) / s[0], (Y - m[1]) / s[1])[:, :q] @ b
        p["_pred"] = quad_terms(*u.T)[:, :q] @ b
        p["_r2"] = r2
    T, Z = _surface_field(xy, z, ctx, p, fn)
    return d, xy, z, T, Z


def g_contour(ax, df, p, ctx):
    d, xy, z, T, Z = _xyz_field(df, p, ctx)
    lv = matplotlib.ticker.MaxNLocator(int(p.get("levels") or 8)).tick_values(np.nanmin(Z), np.nanmax(Z))
    im = ax.tricontourf(T, Z, levels=lv, cmap=ctx.seq(p.get("cmap")))
    cs = ax.tricontour(T, Z, levels=lv, colors=INK, linewidths=.4, alpha=.6)
    if p.get("values"):
        for t in ax.clabel(cs, fontsize=max(ctx.fs - .5, ctx.j["fmin"]), fmt="%g"):
            t.set_bbox(dict(fc="white", ec="none", alpha=.7, pad=.3))
    ax.scatter(*xy.T, s=9, color="white", edgecolors=INK, linewidths=.6, zorder=6, clip_on=False)
    _cbar(ax, im, p.get("value_label") or p["z"], ctx)
    ax.margins(.04)
    return []


def style3d(ax, p, ctx):
    ax.set_proj_type("persp" if p.get("persp") else "ortho")
    ax.view_init(elev=float(p.get("elev") or 24), azim=float(p["azim"] if p.get("azim") is not None else -58))
    for a in (ax.xaxis, ax.yaxis, ax.zaxis):
        a.set_pane_color((1, 1, 1, 0))
        a.line.set(color=INK, linewidth=.6)
        a._axinfo["grid"].update(color=GRID, linewidth=.4)
        a._axinfo["tick"].update(inward_factor=0, outward_factor=.12)
        a._axinfo["tick"]["linewidth"] = {True: .5, False: .5}
        if not cat_axis(a):
            a.set_major_locator(matplotlib.ticker.MaxNLocator(4 if ctx.size[0] < 100 or len(ctx.spec["panels"]) > 1 else 5))
        cat = cat_axis(a) and not (a is ax.yaxis and p.get("_ynum"))
        a.set_tick_params(pad=-3)
        a.labelpad = 4 if cat else -5
        if cat:
            for t in a.get_ticklabels():
                t.set(ha="right" if a is ax.xaxis else "left", va="center", rotation=22 if a is ax.xaxis else 0, rotation_mode="anchor")
    ax.zaxis.labelpad = -6
    ax.zaxis.set_rotate_label(False)
    ax.zaxis.label.set_rotation(90)
    ax.set_zlabel(p.get("zlabel") or p.get("_z") or p.get("z") or "")
    if p.get("zlim"):
        ax.set_zlim([float(v) for v in aslist(p["zlim"])])
    ax.set_box_aspect((1, 1, .78), zoom=1.0)
    p["_view"] = f"仰角 {ax.elev:g}°、方位角 {ax.azim:g}°"


def g_surface(ax, df, p, ctx):
    d, xy, z, T, Z = _xyz_field(df, p, ctx)
    cm = LinearSegmentedColormap.from_list("sf", ctx.seq(p.get("cmap"))(np.linspace(.12, 1, 128)))
    lo, hi = min(np.nanmin(Z), z.min()), max(np.nanmax(Z), z.max())
    norm = plt.Normalize(np.nanmin(Z), np.nanmax(Z))
    im = ax.plot_trisurf(T, Z, cmap=cm, norm=norm, linewidth=0, antialiased=False, alpha=.88, shade=False)
    im.set_rasterized(True)
    base = lo - (hi - lo) * (.45 if p.get("floor") else .06)
    if p.get("floor"):
        ax.tricontour(T, Z, levels=8, zdir="z", offset=base, cmap=cm, norm=norm, linewidths=.8)
    ax.set_zlim(base, hi + (hi - lo) * .05)
    if p.get("stems") and p.get("fit"):       # 殘差線：量測值到模型面
        for q, a_, b_ in zip(xy, z, p["_pred"]):
            ax.plot([q[0]] * 2, [q[1]] * 2, [a_, b_], color="#C2410C", lw=.6)
        p["_resid"] = True
    ax.scatter(*xy.T, z, s=8, color="white", edgecolors=INK, linewidths=.6, depthshade=False)
    _cbar3(ax, im, p.get("value_label") or p["z"], ctx)
    style3d(ax, p, ctx)
    if not any(q.get("type") == "contour" and q.get("z") == p["z"] for q in ctx.spec["panels"]):
        ctx.note("建議", "二維對照", f"子圖 {p['id']}：曲面背面會被遮住且難以讀值，建議並列同資料之 contour")
    return []


def _cbar3(ax, im, label, ctx):
    cb = ax.figure.colorbar(im, ax=ax, fraction=.045, pad=.1, aspect=18, shrink=.7)
    cb.outline.set_visible(False)
    cb.solids.set_alpha(1)
    cb.ax.tick_params(width=.5, length=2, labelsize=ctx.fs)
    cb.set_label(label, fontsize=ctx.fs)


def _pts3(ax, P, g, val, sz, p, ctx, vlabel):
    lo = P[:, 2].min() - np.ptp(P[:, 2]) * .08
    if p.get("stems"):
        for q in P:
            ax.plot([q[0]] * 2, [q[1]] * 2, [lo, q[2]], color="#B5B5B5", lw=.5, zorder=1)
        ax.scatter(P[:, 0], P[:, 1], np.full(len(P), lo), s=3, color="#B5B5B5", depthshade=False)
        ax.set_zlim(lo, None)
    s = 14 if sz is None else sz / sz.max() * 110
    kw = dict(edgecolors="white", linewidths=.4, depthshade=False)
    if val is not None:
        im = ax.scatter(*P.T, c=val, cmap=LinearSegmentedColormap.from_list("p3", ctx.seq(p.get("cmap"))(np.linspace(.18, 1, 128))), s=s, alpha=.9, **kw)
        _cbar3(ax, im, vlabel, ctx)
        return []
    if g is None:
        ax.scatter(*P.T, color=p.get("color") or ctx.pal[0], s=s, alpha=.8, **kw)
        if p.get("ellipsoid") and len(P) >= 5:
            ellipsoid(ax, P, p.get("color") or ctx.pal[0])
            p["_ellipsoid"] = True
        return []
    gs = uniq(g, p.get("group_order"))
    for k in gs:
        m = (g == k).to_numpy()
        ax.scatter(*P[m].T, color=ctx.color(k), marker=ctx.marker(k), s=s if np.isscalar(s) else s[m], alpha=.8, **kw)
        if p.get("ellipsoid"):
            if m.sum() < 5:
                raise PlotError(f"「{k}」少於 5 筆，無法計算 95% 橢球")
            ellipsoid(ax, P[m], ctx.color(k))
            p["_ellipsoid"] = True
    return [("marker", k) for k in gs]


def g_scatter3d(ax, df, p, ctx):
    need(p, "x", "y", "z")
    c = [p["x"], p["y"], p["z"]]
    g, v, sz = p.get("group"), p.get("value"), p.get("size")
    if g and v:
        raise PlotError("scatter3d 的 group 與 value 都使用顏色，只能擇一")
    d = clean(df, c + [g, v, sz], ctx, p["id"], c + [v, sz])
    if sz and (d[sz] <= 0).any():
        raise PlotError("氣泡大小欄須為正值")
    L = _pts3(ax, d[c].to_numpy(float), d[g] if g else None, d[v].to_numpy(float) if v else None, d[sz].to_numpy(float) if sz else None, p, ctx, p.get("value_label") or v)
    if sz:
        ctx.note("待確認", "氣泡大小", f"子圖 {p['id']}：大小代表「{sz}」（面積成正比，最大 {d[sz].max():g}），圖中無大小圖例，請於圖說說明")
    for k in (uniq(d[g]) if g else ["全部"]):
        rec(ctx, p["id"], 組別=str(k), n=int((d[g] == k).sum()) if g else len(d))
    style3d(ax, p, ctx)
    ctx.note("建議", "二維對照", f"子圖 {p['id']}：三維散佈無法準確讀值；若要比較數值，建議並列兩兩變數之 scatter")
    return L


def g_pca3d(ax, df, p, ctx):
    g = p.get("group")
    cols = aslist(p.get("y")) or [c for c in df.columns if is_num(df[c]) and c != g]
    if len(cols) < 3:
        raise PlotError("pca3d 至少需 3 個數值欄")
    d = clean(df, cols + [g], ctx, p["id"], cols)
    Z = d[cols].to_numpy(float)
    if (Z.std(0) == 0).any():
        raise PlotError("PCA 欄位有常數欄，請移除")
    Z = (Z - Z.mean(0)) / Z.std(0, ddof=1)
    U, S, Vt = np.linalg.svd(Z, full_matrices=False)
    sg = np.sign(Vt[np.arange(3), np.abs(Vt[:3]).argmax(1)])
    T, ev = (U * S)[:, :3] * sg, S ** 2 / (S ** 2).sum() * 100
    L = _pts3(ax, T, d[g] if g else None, None, None, p, ctx, "")
    p["xlabel"], p["ylabel"], p["_z"] = (f"PC{i + 1} ({ev[i]:.1f}%)" for i in range(3))
    rec(ctx, p["id"], n=len(d), 變數=len(cols), PC1=f"{ev[0]:.1f}%", PC2=f"{ev[1]:.1f}%", PC3=f"{ev[2]:.1f}%", 前處理="各欄標準化")
    if ev[2] < 10:
        ctx.note("建議", "第三主成分", f"子圖 {p['id']}：PC3 只解釋 {ev[2]:.1f}%，改用二維 pca 較清楚")
    style3d(ax, p, ctx)
    return L


def g_waterfall3d(ax, df, p, ctx):
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    need(p, "x", "y", "z")
    x, y, z = p["x"], p["y"], p["z"]
    d = clean(df, [x, y, z], ctx, p["id"], [x, z])
    ks = uniq(d[y], p.get("order"))
    num = is_num(d[y])
    if num and not p.get("order"):
        ks = sorted(ks)
    if len(ks) > 12:
        ctx.note("建議", "條數過多", f"子圖 {p['id']}：{len(ks)} 條會互相遮蔽，建議改 heatmap")
    pos = [float(k) for k in ks] if num else list(range(len(ks)))
    base = 0 if d[z].min() >= 0 and not p.get("zlim") else float(aslist(p["zlim"])[0]) if p.get("zlim") else d[z].min()
    cm = ctx.seq(p.get("cmap"))
    for i in np.argsort(pos)[::-1]:
        s = d[d[y] == ks[i]].groupby(x)[z].agg(["mean", "size"])
        if s["size"].max() > 1:
            ctx.note("待確認", "重複列", f"子圖 {p['id']}：同一 {x}×{y} 有多筆，已取平均")
        X, Zv = s.index.to_numpy(float), s["mean"].to_numpy()
        c = cm(.35 + .6 * i / max(len(ks) - 1, 1))
        v = [(X[0], pos[i], base), *zip(X, [pos[i]] * len(X), Zv), (X[-1], pos[i], base)]
        ax.add_collection3d(Poly3DCollection([v], facecolor=(*c[:3], .35), edgecolor="none"))
        ax.plot(X, [pos[i]] * len(X), Zv, color=c, lw=ctx.lw)
        k = Zv.argmax()
        rec(ctx, p["id"], 組別=str(ks[i]), 點數=len(X), 最大值=float(Zv[k]), 最大值位置=float(X[k]))
    ax.set_xlim(d[x].min(), d[x].max())
    ax.set_ylim(min(pos), max(pos)) if len(pos) > 1 else None
    ax.set_zlim(base, d[z].max() * 1.03)
    if not num:
        ax.set_yticks(pos, [str(k) for k in ks])
    elif len(ks) <= 7:
        ax.set_yticks(pos, [f"{k:g}" for k in ks])
        p["_ynum"] = True
    style3d(ax, p, ctx)
    ctx.note("建議", "二維對照", f"子圖 {p['id']}：前方曲線會遮住後方；讀取數值請並列 line 或 heatmap")
    return []


def g_bar3d(ax, df, p, ctx):
    need(p, "x", "y", "z")
    x, y, z = p["x"], p["y"], p["z"]
    d = clean(df, [x, y, z], ctx, p["id"], [z])
    if d.duplicated([x, y]).any():
        ctx.note("待確認", "重複列", f"子圖 {p['id']}：同一格有多筆，已取平均")
    if (d[z] < 0).any():
        raise PlotError("bar3d 不接受負值，因為負向柱體會被遮住；請改 heatmap 並設 center=0")
    xs, ys = uniq(d[x], p.get("order")), uniq(d[y], p.get("group_order"))
    M = d.pivot_table(index=y, columns=x, values=z, aggfunc="mean").reindex(index=ys, columns=xs)
    if M.isna().any().any():
        ctx.note("待確認", "空格", f"子圖 {p['id']}：{int(M.isna().sum().sum())} 格無資料，未畫柱")
    cm, nm = ctx.seq(p.get("cmap")), plt.Normalize(0, np.nanmax(M))
    for i in range(len(ys)):
        for j in range(len(xs)):
            v = M.iloc[i, j]
            if np.isfinite(v):
                ax.bar3d(j - .3, i - .3, 0, .6, .6, v, color=cm(.25 + .7 * nm(v)), edgecolor="white", linewidth=.3, shade=True)
                rec(ctx, p["id"], 組別=f"{xs[j]}｜{ys[i]}", 數值=float(v))
    ax.set_xticks(range(len(xs)), [str(k) for k in xs])
    ax.set_yticks(range(len(ys)), [str(k) for k in ys])
    ax.set_zlim(0, None)
    style3d(ax, p, ctx)
    ctx.note("待確認", "三維長條", f"子圖 {p['id']}：後排柱體會被遮住，高度難以準確比較；論文建議改 heatmap（同欄位加 --values）")
    return []


def g_ternary(ax, df, p, ctx):
    """a 上、b 左下、c 右下；a 刻度在左邊、b 在底邊、c 在右邊。"""
    cols = aslist(p.get("y"))
    if len(cols) != 3:
        raise PlotError("ternary 的 y 須為三個成分欄，順序為 上,左下,右下")
    g, v, lab = p.get("group"), p.get("value"), p.get("label")
    if g and v and not p.get("fill"):
        raise PlotError("ternary 的 group 與 value 都使用顏色，只能擇一；要同時呈現請加 fill（底色為 value、符號為 group）")
    d = clean(df, cols + [g, v, lab], ctx, p["id"], cols + [v])
    A = d[cols].to_numpy(float)
    if (A < 0).any():
        raise PlotError("三角圖成分不可為負值")
    tot = A.sum(1)
    if (tot == 0).any():
        raise PlotError("有資料列三成分總和為 0，無法換算比例")
    if np.allclose(tot, 1, atol=.011) or np.allclose(tot, 100, atol=1.1):
        if np.abs(tot / np.median(tot) - 1).max() > 1e-6:
            ctx.note("待確認", "總和", f"子圖 {p['id']}：部分資料列總和因捨入不等於 100%，已按比例調整")
    elif p.get("normalize"):
        ctx.note("待確認", "換算比例", f"子圖 {p['id']}：三欄原始總和為 {tot.min():.4g}–{tot.max():.4g}，已換算為占三者合計之百分比，絕對用量不再可見")
    else:
        raise PlotError(f"三成分總和須為 1 或 100（目前 {tot.min():.4g}–{tot.max():.4g}）；若要換算為三者相對比例，請加 normalize")
    A = A / tot[:, None]
    XY = lambda q: np.c_[q[:, 2] + q[:, 0] / 2, q[:, 0] * S3]
    P = XY(A)
    ax.set_aspect("equal")
    ax.set_axis_off()
    im, gi = None, None
    if p.get("guide") is not None:
        key = str(p["guide"])
        hit = np.flatnonzero(d[lab].astype(str) == key) if lab else np.array([], int)
        if len(hit) > 1:
            raise PlotError(f"guide「{key}」對應 {len(hit)} 列，請改用不重複的名稱或列序號")
        if not len(hit):
            if not key.isdigit() or not 1 <= int(key) <= len(d):
                raise PlotError("guide 請填 label 欄中的名稱，或資料列序號（由 1 起算）")
            hit = [int(key) - 1]
        gi = int(hit[0])
    if p.get("fill"):
        if not v:
            raise PlotError("fill 需要 value 欄")
        z, fn = d[v].to_numpy(float), None
        if p.get("fit"):
            if p["fit"] != "quadratic":
                raise PlotError("ternary 的 fit 只支援 quadratic（Scheffé 二次混合模型）")
            b, r2, _ = _lsq(scheffe_terms(*A.T), z, [cols[0], cols[1], cols[2], f"{cols[0]}×{cols[1]}", f"{cols[0]}×{cols[2]}", f"{cols[1]}×{cols[2]}"], ctx, p["id"], "Scheffé 二次混合模型（成分以 0–1 計）")
            p["_r2"] = r2
            fn = lambda X, Y: scheffe_terms(Y / S3, 1 - Y / S3 - (X - Y / S3 / 2), X - Y / S3 / 2) @ b
        T, Z = _surface_field(P, z, ctx, p, fn)
        lv = matplotlib.ticker.MaxNLocator(int(p.get("levels") or 7)).tick_values(np.nanmin(Z), np.nanmax(Z))
        im = ax.tricontourf(T, Z, levels=lv, cmap=ctx.seq(p.get("cmap")), zorder=1)
        ax.tricontour(T, Z, levels=lv, colors=INK, linewidths=.35, alpha=.55, zorder=2)
    for k in np.arange(.2, .99, .2):                        # 格線與刻度
        for s, e in (((k, 1 - k, 0), (k, 0, 1 - k)), ((0, k, 1 - k), (1 - k, k, 0)), ((1 - k, 0, k), (0, 1 - k, k))):
            q = XY(np.array([s, e]))
            ax.plot(*q.T, color="#BDBDBD" if im else GRID, lw=.5, zorder=2.2, alpha=.6 if im else 1)
        for s, dx, dy, ha, va in (((k, 1 - k, 0), -.025, 0, "right", "center"), ((0, k, 1 - k), 0, -.03, "center", "top"), ((1 - k, 0, k), .025, 0, "left", "center")):
            q = XY(np.array([s]))[0]
            if gi is not None and abs(A[gi][{"right": 0, "center": 1, "left": 2}[ha]] - k) < .11:
                continue                                 # 讓位給引導線數值
            ax.text(q[0] + dx, q[1] + dy, f"{k * 100:.0f}", ha=ha, va=va)
    ax.plot([0, 1, .5, 0], [0, 0, S3, 0], color=INK, lw=.8, zorder=3, solid_joinstyle="round")
    nm = [c if re.search(r"[（(]", c) else f"{c} (%)" for c in (aslist(p.get("corner_labels")) or cols)]
    for t, mid, nrm, al, r in ((nm[0], (.25, S3 / 2), (-S3, .5), (.5, S3), 60), (nm[1], (.5, 0), (0, -1), (-1, 0), 0), (nm[2], (.75, S3 / 2), (S3, .5), (.5, -S3), -60)):
        mid, nrm, al = map(np.array, (mid, nrm, al))
        ax.text(*(mid + nrm * .2), t, rotation=r, rotation_mode="anchor", ha="center", va="center")
        ax.annotate("", mid + nrm * .125 + al * .13, mid + nrm * .125 - al * .13, arrowprops=dict(arrowstyle="-|>", color=MUTED, lw=.6, mutation_scale=6))   # 遞增方向
    kw = dict(s=16, edgecolors="white", linewidths=.4, zorder=5)
    L = []
    if g:
        for k in uniq(d[g], p.get("group_order")):
            m = (d[g] == k).to_numpy()
            ax.scatter(*P[m].T, color=ctx.color(k), marker=ctx.marker(k), **kw)
            L.append(("marker", k))
            rec(ctx, p["id"], 組別=str(k), n=int(m.sum()))
    elif v and not im:
        im = ax.scatter(*P.T, c=d[v], cmap=LinearSegmentedColormap.from_list("t3", ctx.seq(p.get("cmap"))(np.linspace(.18, 1, 128))), **{**kw, "s": 22, "edgecolors": INK})
        rec(ctx, p["id"], n=len(d), 最小=float(d[v].min()), 最大=float(d[v].max()))
    elif im:
        ax.scatter(*P.T, color="white", **{**kw, "s": 10, "edgecolors": INK, "linewidths": .6})
    else:
        ax.scatter(*P.T, color=p.get("color") or ctx.pal[0], **kw)
        rec(ctx, p["id"], n=len(d))
    if im is not None:
        _cbar(ax, im, p.get("value_label") or v, ctx)
    if gi is not None:                                      # 三條虛線指向三軸坐標值
        a, b_, c = A[gi]
        o = P[gi]
        for s, val, dx, dy, ha, va in (((a, 1 - a, 0), a, -.022, .012, "right", "bottom"), ((0, b_, 1 - b_), b_, .012, -.022, "left", "top"), ((1 - c, 0, c), c, .022, .012, "left", "bottom")):
            q = XY(np.array([s]))[0]
            ax.plot(*np.c_[o, q], color="#C2410C", lw=.9, ls=(0, (4, 2)), zorder=4)
            ax.annotate(f"{val * 100:.1f}", q + np.array([dx, dy]), ha=ha, va=va, color="#9A3412", fontweight="bold", zorder=8,
                        bbox=dict(fc="white", ec="none", alpha=.9, pad=.5))
        ax.scatter(*o, s=34, facecolors="none", edgecolors="#C2410C", linewidths=1.1, zorder=6)
        if lab:
            ax.annotate(str(d[lab].iloc[gi]), o, xytext=(5, 4), textcoords="offset points", fontweight="bold", zorder=8, bbox=dict(fc="white", ec="none", alpha=.8, pad=.4))
        rec(ctx, p["id"], 項目=f"引導線 {key}", **{cols[i]: f"{A[gi][i] * 100:.2f}%" for i in range(3)})
        p["_guide"] = key
    ax.set_xlim(-.1, 1.1)
    ax.set_ylim(-.25, S3 + .04)
    p["xlabel"] = p["ylabel"] = ""
    return L


# ───────────────────────── 三維統計分布圖 ─────────────────────────
def _joint(df, p, ctx, least):
    need(p, "x", "y")
    d = clean(df, [p["x"], p["y"]], ctx, p["id"], [p["x"], p["y"]])
    A = d[[p["x"], p["y"]]].to_numpy(float)
    if len(A) < least:
        raise PlotError(f"聯合分布至少需 {least} 筆，目前 {len(A)} 筆；請改 scatter 顯示原始點")
    if (A.std(0) == 0).any():
        raise PlotError("x 或 y 為常數，沒有分布可畫")
    if abs(np.corrcoef(A.T)[0, 1]) > .9999:
        raise PlotError("x 與 y 幾乎完全線性相關，無法估計二維密度；請改 scatter")
    if len(A) < 50:
        ctx.note("待確認", "樣本數偏少", f"子圖 {p['id']}：{len(A)} 筆估計二維分布，形狀不穩定，僅供參考")
    return A


def _joint_density(df, p, ctx, m=90):
    """聯合機率密度：預設核密度（Scott 帶寬）；fit=normal 為二維常態模型。"""
    A = _joint(df, p, ctx, 10)
    mu, C = A.mean(0), np.cov(A.T)
    sd, r = np.sqrt(np.diag(C)), np.corrcoef(A.T)[0, 1]
    if p.get("fit") not in (None, "normal"):
        raise PlotError("聯合機率密度的 fit 只支援 normal（二維常態）")
    if p.get("fit"):
        f = stats.multivariate_normal(mu, C).pdf
        lo, hi, kind = np.minimum(mu - 3.3 * sd, A.min(0)), np.maximum(mu + 3.3 * sd, A.max(0)), "二維常態模型"
        ctx.note("待確認", "分布假設", f"子圖 {p['id']}：曲面為假設二維常態所得，不是資料已符合常態的證明")
    else:
        k = stats.gaussian_kde(A.T)
        bw = np.sqrt(np.diag(k.covariance))
        f = lambda q: k(np.moveaxis(q, -1, 0).reshape(2, -1)).reshape(q.shape[:-1])
        lo, hi, kind = A.min(0) - 3 * bw, A.max(0) + 3 * bw, "核密度估計（Scott 帶寬）"
    for i, c in enumerate((p["x"], p["y"])):
        if A[:, i].min() >= 0 > lo[i]:
            lo[i] = 0
            ctx.note("待確認", "邊界", f"子圖 {p['id']}：「{c}」無負值，圖面由 0 起；0 附近之密度可能低估")
    gx, gy = (np.linspace(lo[i], hi[i], m) for i in (0, 1))
    X, Y = np.meshgrid(gx, gy)
    Z = f(np.stack([X, Y], -1))
    dA = (gx[1] - gx[0]) * (gy[1] - gy[0])
    s = np.sort(Z.ravel())[::-1]
    cum = np.cumsum(s) * dA
    pr = (95, 80, 50)
    if cum[-1] < .955:
        ctx.note("待確認", "機率範圍", f"子圖 {p['id']}：圖面只涵蓋 {cum[-1] * 100:.0f}% 機率，等高線以圖面內機率計算")
        cum = cum / cum[-1]
    lv = [float(s[min(np.searchsorted(cum, q / 100), len(s) - 1)]) for q in pr]
    i = np.unravel_index(Z.argmax(), Z.shape)
    rec(ctx, p["id"], n=len(A), 方法=kind, x平均=float(mu[0]), x標準差=float(sd[0]), y平均=float(mu[1]), y標準差=float(sd[1]), 相關係數=float(r),
        密度最高處=[float(X[i]), float(Y[i])], 圖面內機率=float(Z.sum() * dA))
    p["_density"] = kind
    return A, X, Y, Z, dict(zip(pr, lv))


def g_kde2d(ax, df, p, ctx):
    A, X, Y, Z, lv = _joint_density(df, p, ctx, 140)
    cm = LinearSegmentedColormap.from_list("k2", ctx.seq(p.get("cmap"))(np.linspace(.18, .85, 64)))
    L = [lv[95], lv[80], lv[50]]
    if len(set(L)) < 3:
        raise PlotError("密度過度集中，無法區分 50／80／95% 範圍；請改 scatter")
    ax.contourf(X, Y, Z, levels=[*L, Z.max() * 1.001], colors=[cm(.05), cm(.45), cm(.9)], alpha=.9)
    cs = ax.contour(X, Y, Z, levels=L, colors=INK, linewidths=.5)
    for t in ax.clabel(cs, fmt={v: f"{k}%" for k, v in lv.items()}, fontsize=max(ctx.fs - .5, ctx.j["fmin"])):
        t.set_bbox(dict(fc="white", ec="none", alpha=.75, pad=.3))
    if len(A) <= 2000:
        ax.scatter(*A.T, s=4, color=INK, alpha=.45, lw=0, zorder=4)
    p["_hdr"] = True
    return []


def g_kde3d(ax, df, p, ctx):
    A, X, Y, Z, lv = _joint_density(df, p, ctx)
    cm = LinearSegmentedColormap.from_list("k3", ctx.seq(p.get("cmap"))(np.linspace(.1, 1, 128)))
    top = Z.max()
    e = math.floor(math.log10(top))
    k = 10.0 ** -e if abs(e) >= 2 else 1       # 以 10 的次方縮放，避免刻度出現長串小數
    W = Z * k
    base = -W.max() * .5 if p.get("floor") else 0
    ax.plot_surface(X, Y, np.where(Z < top * .004, np.nan, W), cmap=cm, vmin=0, vmax=W.max(), rcount=90, ccount=90, linewidth=0, antialiased=False, alpha=.93, shade=False)
    ax.collections[-1].set_rasterized(True)
    if p.get("floor"):
        ax.contour(X, Y, W, levels=[lv[q] * k for q in (95, 80, 50)], zdir="z", offset=base, colors=[cm(.35), cm(.6), cm(.95)], linewidths=.9)
        p["_hdr"] = True
    ax.set_zlim(base, W.max() * 1.04)
    ax.set_xlim(X.min(), X.max())
    ax.set_ylim(Y.min(), Y.max())
    p["zlabel"] = p.get("zlabel") or ctx.t("機率密度", "Density") + (f" (×{10.0 ** e:g})" if k != 1 else "")
    style3d(ax, p, ctx)
    if p.get("floor"):                          # 底部為投影區，不標負刻度
        tk = [v for v in matplotlib.ticker.MaxNLocator(3).tick_values(0, W.max()) if 0 <= v <= W.max()]
        ax.set_zticks(tk, [f"{v:g}" for v in tk])
    if not any(q.get("type") == "kde2d" for q in ctx.spec["panels"]):
        ctx.note("建議", "二維對照", f"子圖 {p['id']}：曲面高度是密度，不是機率；要讀出範圍請並列 kde2d")
    return []


def g_hist3d(ax, df, p, ctx):
    A = _joint(df, p, ctx, 20)
    nb = []
    for i in (0, 1):
        nb.append(int(p["bins"]) if p.get("bins") else int(np.clip(len(np.histogram_bin_edges(A[:, i], "fd")) - 1, 5, 10)))
    H, ex, ey = np.histogram2d(*A.T, bins=nb)
    V = H / len(A) * 100 if p.get("percent") else H
    i, j = np.nonzero(H)
    dx, dy = ex[1] - ex[0], ey[1] - ey[0]
    h = V[i, j]
    cm = ctx.seq(p.get("cmap"))
    ax.bar3d(ex[i] + dx * .06, ey[j] + dy * .06, 0, dx * .88, dy * .88, h, color=cm(.22 + .72 * h / h.max()), edgecolor="white", linewidth=.25, shade=True)
    ax.set_zlim(0, h.max() * 1.03)
    rec(ctx, p["id"], n=len(A), 組數=f"{nb[0]} × {nb[1]}", x組距=float(dx), y組距=float(dy), 最高格筆數=int(H.max()),
        最高格範圍=f"{ex[np.unravel_index(H.argmax(), H.shape)[0]]:.4g} 起 × {ey[np.unravel_index(H.argmax(), H.shape)[1]]:.4g} 起", 空格數=int((H == 0).sum()))
    p["zlabel"] = p.get("zlabel") or (ctx.t("相對次數 (%)", "Relative frequency (%)") if p.get("percent") else ctx.t("次數", "Count"))
    style3d(ax, p, ctx)
    ctx.note("待確認", "組距", f"子圖 {p['id']}：形狀隨組距改變（目前 {dx:.3g} × {dy:.3g}），後排柱體可能被遮住；要讀值請並列 density2d 或 kde2d")
    return []


def g_dist3d(ax, df, p, ctx):
    """各組機率分布沿深度軸排列。error_col 有值時為「平均值＋標準差」之理論常態。"""
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    fit, ec, cum = p.get("fit"), p.get("error_col"), p.get("cumulative")
    if fit not in (None, "normal", "lognormal"):
        raise PlotError("dist3d 的 fit 只支援 normal、lognormal")
    refs = [float(v) for v in aslist(p.get("refs"))]
    if len(refs) > 1:
        raise PlotError("dist3d 的 refs 只接受一個門檻值")
    M, raw = {}, {}
    if ec:
        need(p, "x", "y")
        d = clean(df, [p["x"], p["y"], ec], ctx, p["id"], [p["y"], ec])
        if d[p["x"]].duplicated().any() or (d[ec] <= 0).any():
            raise PlotError("使用 error_col（標準差）時每組只能一列，且標準差須大於 0")
        for _, r in d.iterrows():
            M[r[p["x"]]] = stats.norm(r[p["y"]], r[ec])
        fit = "normal"
        p["_theory"] = True
    else:
        raw = _groups(df, p, ctx)
        for k, v in raw.items():
            if len(v) < 5 or np.ptp(v) == 0:
                raise PlotError(f"「{k}」筆數少於 5 或全為同值，無法估計分布；請改 strip")
            if fit == "normal":
                M[k] = stats.norm(v.mean(), v.std(ddof=1))
            elif fit == "lognormal":
                if (v <= 0).any():
                    raise PlotError(f"「{k}」含 ≤0 資料，不可用 lognormal")
                M[k] = stats.lognorm(np.log(v).std(ddof=1), scale=np.exp(np.log(v).mean()))
            else:
                M[k] = stats.gaussian_kde(v)
        small = [str(k) for k, v in raw.items() if len(v) < 30]
        if small:
            ctx.note("待確認", "樣本數偏少", f"子圖 {p['id']}：{'、'.join(small)} 少於 30 筆，分布形狀不穩定")
    if len(M) > 8:
        ctx.note("建議", "組數過多", f"子圖 {p['id']}：{len(M)} 組會互相遮蔽，建議改 ridge")
    pdf = (lambda m, x: m(x)) if fit is None else (lambda m, x: m.pdf(x))
    cdf = (lambda m, x: np.array([m.integrate_box_1d(-np.inf, t) for t in np.atleast_1d(x)])) if fit is None else (lambda m, x: np.atleast_1d(m.cdf(x)))
    if fit is None:
        lo = min(v.min() - 3 * math.sqrt(M[k].covariance[0, 0]) for k, v in raw.items())
        hi = max(v.max() + 3 * math.sqrt(M[k].covariance[0, 0]) for k, v in raw.items())
        if min(v.min() for v in raw.values()) >= 0 > lo:
            lo = 0
            ctx.note("待確認", "邊界", f"子圖 {p['id']}：資料無負值，圖面由 0 起；0 附近之密度可能低估")
    else:
        lo, hi = min(m.ppf(.0008) for m in M.values()), max(m.ppf(.9992) for m in M.values())
    if refs:
        lo, hi = min(lo, refs[0]), max(hi, refs[0])
    xx = np.unique(np.r_[np.linspace(lo, hi, 260), refs])
    curves = {k: (cdf if cum else pdf)(m, xx) for k, m in M.items()}
    ks, lab, many = list(M), [], len(M) > len(ctx.pal)
    top = max(c.max() for c in curves.values())
    if not many:
        for k in ks:
            ctx.color(k)                    # 先依資料順序登錄顏色，再由後往前畫
    for i in range(len(ks) - 1, -1, -1):
        k, y = ks[i], curves[ks[i]]
        c = ctx.seq()(.35 + .6 * i / (len(ks) - 1)) if many else ctx.color(k)
        poly = lambda X, Y: [[(X[0], i, 0), *zip(X, [i] * len(X), Y), (X[-1], i, 0)]]
        ax.add_collection3d(Poly3DCollection(poly(xx, y), facecolor=(*to_rgb(c), .1 if cum else .28), edgecolor="none"))
        if refs and (xx <= refs[0]).sum() > 1 and not cum:
            s = xx <= refs[0]
            ax.add_collection3d(Poly3DCollection(poly(xx[s], y[s]), facecolor=(*to_rgb(c), .85), edgecolor="none"))
        ax.plot(xx, [i] * len(xx), y, color=c, lw=ctx.lw)
        if refs:
            ax.plot([refs[0]] * 2, [i] * 2, [0, float(np.interp(refs[0], xx, y))], color=INK, lw=.7, ls="--")
    for k in ks:
        q = {"組別": str(k), "方法": {"normal": "理論常態（給定平均值與標準差）" if ec else "常態模型", "lognormal": "對數常態模型", None: "核密度估計（Scott 帶寬）"}[fit]}
        if ec:
            q.update(平均=float(M[k].mean()), 標準差=float(M[k].std()))
        else:
            q.update(n=len(raw[k]), 平均=float(raw[k].mean()), 標準差=float(raw[k].std(ddof=1)))
        t = str(k)
        if refs:
            pm = float(cdf(M[k], refs[0])[0])
            q.update(門檻=refs[0], 低於門檻機率=pm)
            if not ec:
                q["實際低於門檻比例"] = float((raw[k] < refs[0]).mean())
            t += " (<0.1%)" if pm < .001 else f" ({pm * 100:.1f}%)"
        lab.append(t)
        rec(ctx, p["id"], **q)
    if fit and not ec:
        ctx.note("待確認", "分布假設", f"子圖 {p['id']}：曲線為假設{'常態' if fit == 'normal' else '對數常態'}所得，不是資料已符合該分布的證明")
    if refs:
        ctx.note("待確認", "門檻機率", f"子圖 {p['id']}：低於 {refs[0]:g} 之機率由分布推估，屬尾端推估；報告同列實際比例" if not ec else f"子圖 {p['id']}：低於 {refs[0]:g} 之機率以常態假設計算")
        p["_ref"] = refs[0]
    p["_dist"] = {"normal": "理論常態分布" if ec else "常態模型", "lognormal": "對數常態模型", None: "核密度估計"}[fit] + ("之累積機率" if cum else "")
    ax.set_xlim(lo, hi)
    ax.set_ylim(-.3, len(ks) - .7)
    ax.set_zlim(0, 1 if cum else top * 1.04)
    ax.set_yticks(range(len(ks)), lab)
    val = aslist(p["y"])
    p["xlabel"] = p.get("xlabel") if p.get("xlabel") is not None else (val[0] if len(val) == 1 else "")
    p["ylabel"] = p.get("ylabel") if p.get("ylabel") is not None else (p.get("x") or "")
    p["zlabel"] = p.get("zlabel") or (ctx.t("累積機率 (–)", "Cumulative probability (–)") if cum else ctx.t("機率密度", "Density"))
    style3d(ax, p, ctx)
    ax.yaxis.labelpad = 11 if refs else 5
    ctx.note("建議", "二維對照", f"子圖 {p['id']}：前方分布會遮住後方；要精確比較請並列 ridge 或 box")
    return []


def ellipsoid(ax, P, c):
    """三維常態 95% 橢球（以樣本平均與共變異數計算）。"""
    w, v = np.linalg.eigh(np.cov(P.T))
    u, t = np.meshgrid(np.linspace(0, 2 * np.pi, 25), np.linspace(0, np.pi, 13))
    S = np.stack([np.cos(u) * np.sin(t), np.sin(u) * np.sin(t), np.cos(t)], -1) * np.sqrt(np.maximum(w, 0) * stats.chi2.ppf(.95, 3))
    Q = S @ v.T + P.mean(0)
    ax.plot_wireframe(Q[..., 0], Q[..., 1], Q[..., 2], color=c, lw=.35, alpha=.45)
    return Q


OTHER = ("其他", "其它", "Other", "Others", "other", "others")


def pareto_axis(vmax, step=None, whole=True):
    """柏拉圖數值軸：最大刻度＝最大數值無條件捨去至整十數＋一個刻度間隔（126、間隔 20 → 140）。
    間隔優先取可整除該整十數者；無適當間隔時改捨去至間隔的倍數，使軸端必為刻度且高於最大數值。"""
    end = lambda q: (np.floor(vmax / q + 1e-9) + 1) * q
    if step is None:
        k = 10.0 ** np.floor(np.log10(vmax))
        base = np.floor(vmax / 10 + 1e-9) * 10
        def pick(ms, exact):
            c = [m * e for e in (k / 10, k) for m in ms]
            c = [q for q in c if 4 <= round(end(q) / q) <= 10 and not (whole and abs(q - round(q)) > 1e-9)]
            if exact:
                c = [q for q in c if q >= 10 and abs(base / q - round(base / q)) < 1e-9]
            return min(c, key=lambda q: abs(end(q) / q - 7)) if c else None
        step = pick((1, 2, 2.5, 5), True) or pick((3, 4, 6), True) or pick((1, 2, 2.5, 5), False) or (1.0 if whole else k / 2)
    n = int(round(end(step) / step))
    return n * step, np.arange(n + 1) * step


def g_pareto(ax, df, p, ctx):
    """柏拉圖：由大到小排列＋累積百分比。預設縱式柱狀；horizontal 為橫式長條。
    長條相接並貼齊兩側座標軸；數值軸依最大數值取刻度（pareto_axis），累積軸固定 0–100%，兩軸同以 0 起、同高到頂。
    累積點取在縱柱右側邊線、橫條下側邊線，折線自 0 點起。"""
    need(p, "x")
    x, y, hz = p["x"], p.get("y"), bool(p.get("horizontal"))
    if p.get("group"):
        raise PlotError("pareto 不支援 group；要比較兩期或兩單位，請以 compose 並列兩張柏拉圖")
    if p.get("xlim") or p.get("ylim"):
        raise PlotError("pareto 不接受 xlim、ylim：累積軸固定 0–100%，數值軸上限由最大數值與刻度間隔決定；要改間隔請用 tick_step")
    if y and len(aslist(y)) > 1:
        raise PlotError("pareto 一次只畫一個數值欄；件數與金額請分成兩張")
    d = clean(df, [x, y], ctx, p["id"], [y])
    d[x] = d[x].astype(str).str.strip()
    if y:
        if (d[y] < 0).any():
            raise PlotError("pareto 不接受負值，因為累積百分比會失去意義")
        if d[x].duplicated().any():
            ctx.note("待確認", "重複列", f"子圖 {p['id']}：同一項目有多列，已加總")
        s = d.groupby(x, sort=False)[y].sum()
    else:
        s = d[x].value_counts(sort=False)
    zero = [k for k, v in s.items() if v == 0]
    if zero:
        ctx.note("待確認", "零值項目", f"子圖 {p['id']}：{'、'.join(zero)} 為 0，未畫出")
        s = s[s > 0]
    if len(s) < 2:
        raise PlotError("pareto 至少需 2 個非零項目")
    oth = [k for k in s.index if k in OTHER]
    main = s.drop(oth).sort_values(ascending=False, kind="stable")
    rest = float(s[oth].sum())
    top = int(p["top"]) if p.get("top") else None
    if top is not None and top < 1:
        raise PlotError("top 須為 1 以上的整數")
    n0 = len(main)
    if top and len(main) > top:
        gone = main.iloc[top:]
        ctx.note("待確認", "合併項目", f"子圖 {p['id']}：第 {top} 名以後 {len(gone)} 項（{'、'.join(gone.index[:6])}{'…' if len(gone) > 6 else ''}）併入「其他」")
        rest, main = rest + float(gone.sum()), main.iloc[:top]
    names, v = list(main.index), main.to_numpy(float)
    if rest > 0:                                  # 「其他」一律排最後，因為它不是單一可改善的項目
        names, v = names + [oth[0] if oth else ctx.t("其他", "Other")], np.r_[v, rest]
        if len(main) and rest > main.iloc[0]:
            ctx.note("待確認", "其他過大", f"子圖 {p['id']}：「其他」大於第一名，分類過粗，請先細分再判斷重點項目")
    tot, cum = v.sum(), np.cumsum(v) / v.sum() * 100
    th = float(p.get("threshold") or 80)
    if not 0 < th < 100:
        raise PlotError("threshold 須介於 0 與 100 之間")
    nm = len(main)
    k = min(int(np.argmax(cum >= th - 1e-9)) + 1, nm)   # 累積首次達門檻為止（含跨越的那一項），不含「其他」
    n = len(v)
    c1, c2, cl = p.get("color") or ctx.pal[0], "#B4BCC4", ctx.pal[1] if ctx.pal is not PALETTES["mono"] else INK
    pos, col = np.arange(n), [c1 if i < k else c2 for i in range(n)]
    f0 = max(ctx.fs - .5, ctx.j["fmin"])
    step = float(p["tick_step"]) if p.get("tick_step") else None
    if step is not None and (step <= 0 or v.max() / step > 20):
        raise PlotError("tick_step 須大於 0，且刻度不超過 20 格")
    lim, ticks = pareto_axis(float(v.max()), step, bool(np.allclose(v, np.round(v))))
    fmt = lambda q: f"{q:,.{p['digits']}f}" if p.get("digits") is not None else f"{q:,.0f}" if np.allclose(v, np.round(v)) else f"{q:,.4g}"
    (ax.barh if hz else ax.bar)(pos, v, 1.0, color=col, edgecolor=INK, linewidth=.5, zorder=2)   # 類別間距 0，以細框線分界
    ct = cum / 100 * lim
    edge = pos + .5                           # 該項的累積值在其長條結束處才成立
    lx, ly = np.r_[0, ct], np.r_[-.5, edge]
    ax.plot(*((lx, ly) if hz else (ly, lx)), color=cl, lw=ctx.lw, marker="o", markevery=range(1, n + 1), ms=3.6, mec="white", mew=.5, zorder=5, clip_on=False)
    ax.plot(*((lx, ly) if hz else (ly, lx)), color="white", lw=ctx.lw + 1.4, zorder=4.5)   # 白底線使折線在深色長條上仍可辨
    (ax.axvline if hz else ax.axhline)(th / 100 * lim, color=MUTED, lw=.7, ls="--", zorder=3)
    lum = np.dot(to_rgb(c1), [.299, .587, .114])
    for i in range(n):
        g, c, c0 = v[i] / lim, cum[i] / 100, (cum[i - 1] / 100 if i else 0)   # 以軸長為 1；依序試條外、條內頂端、條底，取不碰折線與百分比者
        txt = fmt(v[i])
        mid, sl = (c + c0) / 2, (c - c0) * .25
        busy = [(mid - sl - .015, mid + sl + .015)]                          # 折線通過長條中央的範圍
        if hz:
            w_ = .026 * len(txt) + .02
            low = c - (c - c0) * min(1, .07 * n)
            busy.append((c, c + .19) if c <= .85 and i < n - 1 else (low - .2, low))
        else:
            w_ = .085
            low = c - (c - c0) * min(1, .14 * n)
            busy.append((c + .01, c + .125) if c <= .9 else (low - .12, low))
        opt = {"out": (g, g + w_), "in": (g - w_, g), "base": (0, w_)}
        ok = [q for q, (l0, l1) in opt.items() if l1 <= 1 and l0 >= 0 and (q == "out" or g >= w_) and all(l1 <= b0 or l0 >= b1 for b0, b1 in busy)]
        put = ok[0] if ok else "in" if g >= w_ else "out"
        ink = ("white" if lum < .6 else INK) if i < k and put != "out" else INK
        bx = dict(fc="white", ec="none", alpha=.85, pad=.2) if put == "out" else None
        at, d_ = (0 if put == "base" else v[i]), -3 if put == "in" else 3
        if hz:
            ax.annotate(txt, (at, i), xytext=(d_, 0), textcoords="offset points", ha="right" if put == "in" else "left", va="center", color=ink, fontsize=f0, zorder=6, bbox=bx)
        else:
            ax.annotate(txt, (i, at), xytext=(0, d_ if put != "out" else 2), textcoords="offset points", ha="center", va="top" if put == "in" else "bottom", color=ink, fontsize=f0, zorder=6, bbox=bx)
        if hz:                                  # 接近 100% 時改放折線另一側，避免超出座標框
            if cum[i] > 85:
                xy, off, ha, va = (low * lim, i + .5), (-5, 2), "right", "bottom"
            else:
                xy, off, ha, va = (ct[i], i + .5), (4, 3), "left", "center"
        elif cum[i] > 90 and (i or n == 1):     # 放在折線下方、本項長條的欄寬內
            xy, off, ha, va = (i + .5, low * lim), (-2, -4), "right", "top"
        elif cum[i] > 90:
            xy, off, ha, va = (i + .5, ct[i]), (3, -4), "left", "top"
        elif i == 0 and n * ctx.fs > 48:         # 長條較窄時，首項標籤貼座標軸內側，避免壓到軸刻度
            xy, off, ha, va = (-.5, ct[i]), (2, 3), "left", "bottom"
        else:
            xy, off, ha, va = (i + .5, ct[i]), (-1, 3), "right", "bottom"
        t = ax.annotate(f"{cum[i]:.1f}%" if i < n - 1 else "100%", xy, xytext=off, textcoords="offset points", ha=ha, va=va, fontsize=f0, color=INK, zorder=6,
                        bbox=dict(fc="white", ec="none", alpha=.85, pad=.3), annotation_clip=False)
        t._thin = (0 if i == n - 1 else 1 if i < k else 2, i)   # 擁擠時依序保留：末項、重點項目、其餘
    name = y or ctx.t("次數", "Count")
    pct = dict(functions=(lambda q: q / lim * 100, lambda q: q * lim / 100))
    if hz:
        ax.set_yticks(pos, names)
        ax.set_ylim(n - .5, -.5)          # 長條貼齊上下座標軸
        ax.set_xlim(0, lim)
        ax.set_xticks(ticks)
        ax.tick_params(axis="y", length=0)
        sec = ax.secondary_xaxis("top", **pct)
        sec.set_xticks(range(0, 101, 20))
        sec.set_xlabel(ctx.t("累積百分比 (%)", "Cumulative (%)"))
        p["xlabel"], p["ylabel"] = p.get("xlabel") or name, p.get("ylabel") or ""
    else:
        ax.set_xticks(pos, names)
        ax.set_xlim(-.5, n - .5)          # 長條貼齊左右座標軸
        ax.set_ylim(0, lim)
        ax.set_yticks(ticks)
        sec = ax.secondary_yaxis("right", **pct)
        sec.set_yticks(range(0, 101, 20))
        sec.set_ylabel(ctx.t("累積百分比 (%)", "Cumulative (%)"))
        p["xlabel"], p["ylabel"] = p.get("xlabel") if p.get("xlabel") is not None else x, p.get("ylabel") or name
        if n > 8 or max(len(q) * (2 if has_cjk(q) else 1) for q in names) > 14:
            ctx.note("建議", "橫式較佳", f"子圖 {p['id']}：項目多或名稱長，加 horizontal 改橫式長條，文字不必傾斜")
    sec.tick_params(width=.5, length=2.5, direction=ctx.spec.get("ticks", "out"))
    (sec.spines["top"] if hz else sec.spines["right"]).set_linewidth(max(ctx.j["line"], .5))
    if n > 12:
        ctx.note("建議", "項目過多", f"子圖 {p['id']}：{n} 項，建議以 top 保留前 7～10 項，其餘併入「其他」")
    if n0 >= 3 and k / n0 > .6:
        ctx.note("待確認", "重點不明顯", f"子圖 {p['id']}：{n0} 項中要 {k} 項才達 {th:g}%，各項差異不大，不宜硬指重點少數")
    if not y and tot < 30:
        ctx.note("待確認", "樣本數偏少", f"子圖 {p['id']}：合計僅 {tot:g} 筆，名次容易因幾筆而改變")
    for i in range(n):
        rec(ctx, p["id"], 項目=names[i], 數值=float(v[i]), 占比=float(v[i] / tot * 100), 累積百分比=float(cum[i]), 重點項目=bool(i < k))
    p["_pareto"] = (th, names[:k], float(cum[k - 1]), fmt(tot))
    return []


TYPES = {
    # 名稱: (函式, 中文, 目的, 必要欄位, 出處)
    "bar": (g_bar, "分組長條圖＋誤差線＋原始點", "compare", "x, y[, group]", "AFG AFS F4P VIS ORG"),
    "stacked": (g_stacked, "堆疊／百分比長條圖", "composition", "x, y, group", "AFS F4P VIS ORG"),
    "strip": (g_strip, "原始點＋中位數", "compare", "y[, x]", "AFS ORG"),
    "box": (g_box, "箱形圖＋原始點", "compare", "y[, x]", "AFG AFS ORG"),
    "violin": (g_violin, "小提琴圖", "distribution", "y[, x]", "AFG AFS ORG"),
    "raincloud": (g_raincloud, "雨雲圖", "distribution", "y[, x]", "VIS ORG"),
    "ridge": (g_ridge, "山脊圖", "distribution", "y[, x]", "AFS VIS"),
    "hist": (g_hist, "直方圖", "distribution", "y[, group]", "ORG"),
    "line": (g_line, "趨勢線＋誤差帶", "trend", "x, y[, group]", "AFG AFS F4P VIS ORG"),
    "scatter": (g_scatter, "散佈圖／迴歸信賴帶／氣泡圖", "relation", "x, y[, group, size, fit]", "AFG AFS F4P ORG"),
    "density2d": (g_density2d, "六角格密度圖（大量點）", "relation", "x, y", "AFS"),
    "parity": (g_parity, "預測對實測圖（1:1 線）", "model", "x=實測, y=預測", "PDF 圖例（F4P）"),
    "agreement": (g_agreement, "一致性差值圖（Bland–Altman）", "agreement", "x=方法一, y=方法二", "ORG"),
    "paired": (g_paired, "配對前後連線圖", "paired", "x, y, subject", "AFS ORG"),
    "forest": (g_forest, "森林圖（估計值＋區間）", "effect", "x=項目, y, low, high", "AFS ORG"),
    "heatmap": (g_heatmap, "熱圖", "matrix", "x, y, group 或 x＋多個 y", "AFG AFS F4P VIS ORG"),
    "corr": (g_corr, "相關矩陣", "relation", "y=多欄", "AFS PDF 圖例（F4P）"),
    "pca": (g_pca, "主成分散佈圖＋95% 橢圓", "matrix", "y=多欄[, group]", "AFG AFS"),
    "roc": (g_roc, "ROC 曲線", "model", "x=0/1 真值, y=分數欄", "AFS ORG"),
    "confusion": (g_confusion, "混淆矩陣", "model", "x=實際, y=預測", "AFS ORG"),
    "volcano": (g_volcano, "火山圖", "effect", "x=log2FC, y=p[, label]", "AFS"),
    "radar": (g_radar, "雷達圖", "profile", "x=名稱, y=多指標", "AFS F4P ORG"),
    "ternary": (g_ternary, "三角圖（三成分占比）", "mixture", "y=上,左下,右下[, group, value, label]", "延伸"),
    "contour": (g_contour, "等高線圖（反應曲面俯視）", "response", "x, y, z", "延伸"),
    "surface": (g_surface, "三維曲面圖", "response", "x, y, z", "VIS 延伸"),
    "scatter3d": (g_scatter3d, "三維散佈圖", "relation", "x, y, z[, group 或 value, size]", "延伸"),
    "pca3d": (g_pca3d, "三維主成分散佈圖", "matrix", "y=三欄以上[, group]", "延伸"),
    "waterfall3d": (g_waterfall3d, "三維瀑布圖", "trend", "x, y=深度軸, z", "延伸"),
    "bar3d": (g_bar3d, "三維長條圖", "matrix", "x, y, z", "延伸"),
    "dist3d": (g_dist3d, "三維機率分布圖", "probability", "y[, x]；或 x, y=平均值, error_col=標準差", "延伸"),
    "kde3d": (g_kde3d, "三維聯合機率密度曲面", "probability", "x, y", "延伸"),
    "kde2d": (g_kde2d, "聯合機率等高線圖（50／80／95%）", "probability", "x, y", "延伸"),
    "hist3d": (g_hist3d, "三維直方圖（雙變數次數）", "probability", "x, y", "延伸"),
    "pareto": (g_pareto, "柏拉圖（縱式柱狀；橫式長條加 horizontal）", "priority", "x=項目[, y=件數或金額]", "延伸"),
}

# ───────────────────────── 版面 ─────────────────────────
def rc(ctx, fonts):
    f = ctx.fs
    return {"font.family": "sans-serif", "font.sans-serif": fonts, "font.size": f, "axes.titlesize": f, "axes.labelsize": f, "xtick.labelsize": f,
            "ytick.labelsize": f, "legend.fontsize": f, "legend.title_fontsize": f, "axes.linewidth": max(ctx.j["line"], .5),
            "axes.edgecolor": INK, "axes.labelcolor": INK, "text.color": INK, "xtick.color": INK, "ytick.color": INK,
            "axes.spines.top": bool(ctx.spec.get("box")), "axes.spines.right": bool(ctx.spec.get("box")),
            "xtick.direction": ctx.spec.get("ticks", "out"), "ytick.direction": ctx.spec.get("ticks", "out"),
            "xtick.major.width": .5, "ytick.major.width": .5, "xtick.major.size": 2.5, "ytick.major.size": 2.5,
            "legend.frameon": False, "legend.handlelength": 1.8, "axes.unicode_minus": True, "axes.titlepad": 5, "pdf.fonttype": 42, "ps.fonttype": 42,
            "svg.fonttype": "none", "hatch.linewidth": .5, "figure.facecolor": "white", "savefig.facecolor": "white", "axes.axisbelow": True}


def handle(kind, name, ctx, p):
    c = ctx.color(name)
    if kind == "patch":
        ht = HATCH[ctx.idx(name) % 6] if (p.get("hatch") or ctx.pal is PALETTES["mono"]) else ""
        return Patch(facecolor=c, hatch=ht, edgecolor="white" if ht else "none", lw=0, label=str(name))
    return Line2D([], [], color=c, marker=ctx.marker(name), ms=4, mec="white", mew=.4, lw=ctx.lw if kind == "line" else 0,
                  ls=ctx.dash(name) if kind == "line" else "", label=str(name))


def cat_axis(axis):
    return isinstance(axis.get_major_locator(), matplotlib.ticker.FixedLocator)


def fit_ticks(fig, ax):
    """長類別標籤：先換行不可行時旋轉 35°，避免重疊。"""
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    if ax.name != "rectilinear":
        return
    T = [t for t in ax.get_xticklabels() if t.get_text() and t.get_visible()]
    B = [t.get_window_extent(r) for t in T]
    if any(a.x1 > b.x0 - 1 for a, b in zip(B, B[1:])) and cat_axis(ax.xaxis):
        for t in T:
            t.set(rotation=35, ha="right", rotation_mode="anchor")


def thin_labels(fig, ax):
    """標籤擁擠時隱藏次要者；數值仍完整列於報告。"""
    r = fig.canvas.get_renderer()
    keep = [t.get_window_extent(r) for t in ax.texts if not hasattr(t, "_thin")]
    for t in sorted((t for t in ax.texts if hasattr(t, "_thin")), key=lambda t: t._thin):
        b = t.get_window_extent(r)
        if any(min(b.x1, q.x1) > max(b.x0, q.x0) and min(b.y1, q.y1) > max(b.y0, q.y0) for q in keep):
            t.set_visible(False)
        else:
            keep.append(b)


def build(spec, base="."):
    """依規格建圖，回傳 (fig, axes, ctx, panels)。"""
    if spec.get("journal", "elsevier") not in JOURNALS:
        raise PlotError(f"未知期刊：{spec.get('journal')}；可用 {list(JOURNALS)}")
    if not isinstance(spec.get("palette", "okabe"), list) and spec.get("palette", "okabe") not in PALETTES:
        raise PlotError(f"未知配色：{spec['palette']}；可用 {list(PALETTES)}")
    ctx = Ctx(spec)
    fonts, cjk = setup_fonts(spec.get("font_file"))
    ctx.cjk = cjk
    plt.rcdefaults()
    plt.rcParams.update(rc(ctx, fonts))
    panels = [dict(p) for p in spec["panels"]]
    for i, p in enumerate(panels):
        p.setdefault("id", "abcdefghijkl"[i])
        if p.get("type") not in TYPES:
            raise PlotError(f"未知圖型：{p.get('type')}；可用 {list(TYPES)}")
    ids = [p["id"] for p in panels]
    lay = spec.get("layout") or ([ids] if len(ids) < 3 else [ids[i:i + 2] for i in range(0, len(ids), 2)])
    if len({len(r) for r in lay}) > 1:
        k = np.lcm.reduce([len(r) for r in lay])
        lay = [[c for c in r for _ in range(k // len(r))] for r in lay]
    flat = {c for r in lay for c in r} - {"."}
    if flat != set(ids):
        raise PlotError(f"layout 與子圖不符：layout={sorted(flat)}，panels={ids}")
    w = spec.get("width_mm") or ctx.j["widths"][spec.get("column", "single" if len(ids) == 1 else "double")]
    h = spec.get("height_mm") or (w * .75 if len(ids) == 1 else min(len(lay) * (58 if w > 130 else 52), ctx.j["max_h"] or 230))
    ctx.size = (w, h)
    fig = plt.figure(figsize=(w * MM, h * MM), layout="constrained")
    fig.get_layout_engine().set(w_pad=.05, h_pad=.05, wspace=.05, hspace=.06)
    axes = fig.subplot_mosaic(lay, per_subplot_kw={p["id"]: {"projection": "polar" if p["type"] == "radar" else "3d"} for p in panels if p["type"] == "radar" or p["type"] in DIM3},
                              width_ratios=spec.get("width_ratios"), height_ratios=spec.get("height_ratios"), empty_sentinel=".")
    legends, cache = {}, {}
    # 先登錄全部類別順序，使顏色跨子圖一致
    for p in panels:
        ax = axes[p["id"]]
        src = p["data"] if p.get("data") is not None else spec.get("data")
        if isinstance(src, pd.DataFrame):
            df = src
        else:
            if src is None:
                raise PlotError(f"子圖 {p['id']} 未指定 data")
            fp = str(Path(base) / src) if not os.path.isabs(src) else src
            key = (fp, p.get("sheet"))
            df = cache.setdefault(key, read_table(*key))
        if p.get("where"):
            n0 = len(df)
            df = df.query(p["where"])
            ctx.note("待確認", "篩選", f"子圖 {p['id']}：條件 {p['where']} 由 {n0} 筆取 {len(df)} 筆")
        L = TYPES[p["type"]][0](ax, df, p, ctx)
        for kind, name in L:
            legends.setdefault(str(name), handle(kind, name, ctx, p))
        swap = p.get("_swap")
        dx = p.get("y") if swap else p.get("x")
        dy = "" if swap else p.get("y")
        lab = lambda v: "" if v is None or isinstance(v, list) or "," in str(v) else str(v)
        ax.set_xlabel(lab(dx) if p.get("xlabel") is None else p["xlabel"])
        ax.set_ylabel(lab(dy) if p.get("ylabel") is None else p["ylabel"])
        for a in ("x", "y"):
            if p.get(f"{a}log"):
                if p["type"] in DIM3 or p["type"] == "ternary":
                    raise PlotError(f"{p['type']} 不支援對數軸；請先在資料中取對數並於軸名註明")
                v = [q for l in ax.lines for q in getattr(l, f"get_{a}data")()] + [q for c in ax.collections for q in np.asarray(c.get_offsets())[:, 0 if a == "x" else 1]]
                if any(isinstance(q, (int, float, np.number)) and q <= 0 for q in v):
                    raise PlotError(f"子圖 {p['id']}：{a} 軸含 ≤0 資料，不可用對數軸")
                getattr(ax, f"set_{a}scale")("log")
            if p.get(f"{a}lim"):
                L_ = p[f"{a}lim"]
                getattr(ax, f"set_{a}lim")([float(q) for q in aslist(L_)])
        for r in aslist(p.get("hline")):
            ax.axhline(float(r), color=MUTED, lw=.8, ls="--", zorder=1)
        if p.get("title"):
            ax.set_title(p["title"], loc="left", fontweight="bold")
        if p.get("legend"):                 # 圖內圖例（使用者指定位置）
            hs = [handle(k, n, ctx, p) for k, n in L]
            ax.legend(handles=hs, loc=p["legend"].replace("_", " "))
            for _, n in L:
                legends.pop(str(n), None)
    mode, sz = ctx.j["label"]
    if len(panels) > 1:
        for p in panels:
            s = {"lower": p["id"].lower(), "upper": p["id"].upper(), "paren": f"({p['id']})"}[mode]
            ax = axes[p["id"]]
            flush = ax.name != "rectilinear" or not ax.axison    # 左側無軸名可依附：標號與標題都排在圖內緣
            if flush and p.get("title"):
                ax.set_title("", loc="left")
                ax.annotate(p["title"], (0, 1), xycoords="axes fraction", xytext=(sz * (1.2 if mode != "paren" else 1.7) + 2, 5), textcoords="offset points",
                            ha="left", va="baseline", fontweight="bold", annotation_clip=False)
            t = ax.annotate(s, (0, 1), xycoords="axes fraction", xytext=(0 if flush else -4, 5), textcoords="offset points", ha="left" if flush else "right", va="baseline",
                            fontsize=sz, fontweight="bold", annotation_clip=False)
            t._panel_label = True
            if p.get("horizontal"):                         # 上方有累積軸：標號與標題同高
                if not p.get("title"):
                    ax.set_title(" ", loc="left")
                ax._label_ref = t
    if legends and spec.get("legend", "bottom") != "none":
        hs = list(legends.values())
        loc = {"bottom": "outside lower center", "top": "outside upper center", "right": "outside right upper"}[spec.get("legend", "bottom")]
        ncol = 1 if "right" in loc else min(len(hs), max(1, int(w / (12 + max(len(h.get_label()) * (2 if has_cjk(h.get_label()) else 1) for h in hs) * ctx.fs * .19))))
        fig.legend(handles=hs, loc=loc, ncol=ncol, columnspacing=1.4, handletextpad=.5)
    for a in axes.values():
        fit_ticks(fig, a)
    fig.canvas.draw()
    for _ in range(2):
        for a in axes.values():
            if hasattr(a, "_label_ref"):
                a._label_ref.xy = (0, a._left_title.get_position()[1])
        fig.canvas.draw()
    for a in axes.values():
        if any(hasattr(t, "_thin") for t in a.texts):
            thin_labels(fig, a)
    return fig, axes, ctx, panels


# ───────────────────────── 色覺與檢核 ─────────────────────────
CVD = {"protan": [[.152286, 1.052583, -.204868], [.114503, .786281, .099216], [-.003882, -.048116, 1.051998]],
       "deutan": [[.367322, .860646, -.227968], [.280085, .672501, .047413], [-.011820, .042940, .968881]],
       "tritan": [[1.255528, -.076749, -.178779], [-.078411, .930809, .147602], [.004733, .691367, .303900]]}


def oklab(c, sim=None):
    r = np.array(to_rgb(c))
    r = np.where(r <= .04045, r / 12.92, ((r + .055) / 1.055) ** 2.4)
    if sim:
        r = np.clip(np.array(CVD[sim]) @ r, 0, 1)
    m = np.cbrt(np.array([[.4122214708, .5363325363, .0514459929], [.2119034982, .6806995451, .1073969566], [.0883024619, .2817188376, .6299787005]]) @ r)
    return np.array([[.2104542553, .7936177850, -.0040720468], [1.9779984951, -2.4285922050, .4505937099], [.0259040371, .7827717662, -.8086757660]]) @ m * 100


def color_pairs(cols):
    """任兩色之 OKLab 距離（×100）：一般視覺與三種色覺缺陷中最差者。"""
    out = []
    for i in range(len(cols)):
        for j in range(i):
            n = np.linalg.norm(oklab(cols[i]) - oklab(cols[j]))
            q = {s: np.linalg.norm(oklab(cols[i], s) - oklab(cols[j], s)) for s in CVD}
            s = min(q, key=q.get)
            out.append((j, i, n, s, q[s], abs(oklab(cols[i])[0] - oklab(cols[j])[0])))
    return out


def audit(fig, axes, ctx, panels):
    """成圖檢核：以最終實際尺寸判定。等級：須修正／待確認／無法判定／建議。"""
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    N, j = ctx.note, ctx.j
    w, h = ctx.size
    if ctx.spec.get("width_mm") and round(w, 1) not in j["widths"].values():
        N("待確認", "圖寬", f"圖寬 {w:g} mm 非所選期刊之標準欄寬 {list(j['widths'].values())}")
    if j["max_h"] and h > j["max_h"]:
        N("須修正", "圖高", f"圖高 {h:g} mm 超過 {j['max_h']} mm")
    texts = []
    for a in [*fig.axes]:
        if a.name == "3d":                                # 不呼叫 get_ticklabels：會重設三維刻度位置
            tick, ghost = [], set()
            for ax_ in (a.xaxis, a.yaxis, a.zaxis):
                v0, v1 = sorted(ax_.get_view_interval())
                e = (v1 - v0) * 1e-6
                for k in ax_.majorTicks:
                    (tick.append(k.label1) if v0 - e <= k.get_loc() <= v1 + e else ghost.add(id(k.label1)))
                    ghost.add(id(k.label2))
        else:
            tick = [t for ax_ in (a.xaxis, a.yaxis) for t in ax_.get_ticklabels()]
            ghost = set() if a.axison else {id(t) for t in tick}
        lo, hi = sorted(a.get_xlim()), sorted(a.get_ylim())
        for t in a.findobj(matplotlib.text.Text):
            if not t.get_visible() or not t.get_text().strip() or id(t) in ghost:
                continue
            if t in tick:
                b0, ab = t.get_window_extent(r), a.get_window_extent(r)
                cx, cy = (b0.x0 + b0.x1) / 2, (b0.y0 + b0.y1) / 2
                if a.name == "rectilinear" and not (ab.x0 - 2 <= cx <= ab.x1 + 2 or ab.y0 - 2 <= cy <= ab.y1 + 2):
                    continue
            texts.append((a, t, t.get_window_extent(r), t in tick))
    for L in fig.legends:
        texts += [(None, t, t.get_window_extent(r), False) for t in L.get_texts()]
    seen, uni = set(), []
    for q in texts:
        if id(q[1]) not in seen:
            seen.add(id(q[1]))
            uni.append(q)
    texts = uni
    W, H = fig.canvas.get_width_height()
    small, big, out = set(), set(), set()
    for a, t, b, tk in texts:
        f = t.get_fontsize()
        if f < j["fmin"] - 1e-6:
            small.add(f"{t.get_text()[:12]}（{f:g} pt）")
        if j["fmax"] and f > j["fmax"] + 1e-6 and not getattr(t, "_panel_label", False):
            big.add(f"{t.get_text()[:12]}（{f:g} pt）")
        if b.x0 < -1 or b.y0 < -1 or b.x1 > W + 1 or b.y1 > H + 1:
            out.add(t.get_text().replace("\n", " ")[:14])
    if small:
        N("須修正", "字級過小", f"低於 {j['fmin']} pt：{'、'.join(sorted(small)[:5])}")
    if big:
        N("須修正", "字級過大", f"高於 {j['fmax']} pt：{'、'.join(sorted(big)[:5])}")
    if out:
        N("須修正", "文字超出圖面", "、".join(sorted(out)[:5]))
    hit = set()
    for i in range(len(texts)):
        for k in range(i):
            A, B = texts[i][2], texts[k][2]
            if texts[i][1].get_rotation() % 90 or texts[k][1].get_rotation() % 90:
                continue
            iw, ih = min(A.x1, B.x1) - max(A.x0, B.x0), min(A.y1, B.y1) - max(A.y0, B.y0)
            if iw > 0 and ih > 0 and iw * ih > .1 * min(A.width * A.height, B.width * B.height):
                hit.add(f"「{texts[k][1].get_text()[:10]}」與「{texts[i][1].get_text()[:10]}」".replace("\n", " "))
    if hit:
        N("須修正", "文字重疊", "；".join(sorted(hit)[:4]))
    for p in panels:
        a, pid = axes[p["id"]], p["id"]
        if p["type"] in ("bar", "stacked", "pareto") and (a.get_xlim() if p.get("horizontal") else a.get_ylim())[0] > 0:
            N("須修正", "長條未從 0 起", f"子圖 {pid}：長條以長度表示數值，基準須為 0；要放大差異請改 strip 或 box")
        if p["type"] in ("bar", "stacked", "pareto") and (p.get("ylog") or p["type"] == "pareto" and p.get("xlog")):
            N("須修正", "長條用對數軸", f"子圖 {pid}：對數軸沒有 0，長條長度無意義")
        L = a.get_legend()
        if L is not None and a.name == "rectilinear":
            b = L.get_window_extent(r)
            ins = 0
            for c in a.collections:
                o = np.asarray(c.get_offsets(), float)
                if len(o) and c.get_offset_transform() == a.transData:
                    q = a.transData.transform(o)
                    ins += int(((q[:, 0] > b.x0) & (q[:, 0] < b.x1) & (q[:, 1] > b.y0) & (q[:, 1] < b.y1)).sum())
            for l in a.lines:
                if l.get_transform() == a.transData and len(l.get_xdata()) > 2:
                    q = a.transData.transform(np.c_[a.convert_xunits(l.get_xdata()), a.convert_yunits(l.get_ydata())])
                    ins += int(((q[:, 0] > b.x0) & (q[:, 0] < b.x1) & (q[:, 1] > b.y0) & (q[:, 1] < b.y1)).sum())
            if ins:
                N("須修正", "圖例遮住資料", f"子圖 {pid}：圖例範圍內有 {ins} 個資料點")
        for s, ax_ in (("橫軸", a.xaxis), ("縱軸", a.yaxis)) + ((("高度軸", a.zaxis),) if a.name == "3d" else ()):
            if a.name == "polar" or p["type"] in ("corr", "ternary"):
                continue
            t = ax_.get_label().get_text()
            num = not cat_axis(ax_) or (s == "縱軸" and p.get("_ynum"))
            if num and not t:
                N("須修正", "軸名缺漏", f"子圖 {pid}：{s}沒有標題")
            elif num and not re.search(r"[（(\[/%].*|PC\d|密度|次數|件數|Density|Count|率|rate|log", t):
                N("待確認", "單位", f"子圖 {pid}：{s}「{t}」未見單位；無因次量請於圖說註明")
    grp = {}
    for p in panels:
        if p.get("compare"):
            grp.setdefault(p["compare"], []).append(p["id"])
    for g, ids in grp.items():
        if len({tuple(np.round(axes[i].get_ylim(), 9)) for i in ids}) > 1:
            N("待確認", "比較組縱軸不同", f"子圖 {'、'.join(ids)} 屬同一比較組但縱軸範圍不同；請以 ylim 統一或於圖說註明")
    used = {}
    for n, c in ctx.used:
        used.setdefault(c, []).append(n)
    dup = [v for v in used.values() if len(v) > 1]
    if dup:
        N("須修正", "同色不同義", "；".join("＝".join(v) for v in dup[:3]) + " 使用同一顏色；請以 color_map 區分")
    if ctx.pal is not PALETTES["mono"] and len(used) > 1:
        cs = list(used)
        redundant = all(p["type"] in ("line", "scatter", "parity", "pca", "roc", "forest", "radar", "box", "strip", "violin", "raincloud", "ridge", "paired", "ternary", "scatter3d", "pca3d")
                        or p.get("hatch") or not (p.get("group") or p["type"] == "hist") for p in panels)
        for a_, b_, n, s, q, dl in color_pairs(cs):
            if n < 15 or q < 8:
                lv = "建議" if redundant and n >= 12 else "須修正" if min(n, q) < 5 and not redundant else "待確認"
                N(lv, "顏色不易分辨", f"{used[cs[a_]][0]}／{used[cs[b_]][0]}：一般 {n:.0f}、{s} {q:.0f}" + ("（已有形狀、線型或位置輔助）" if redundant else "；請加 hatch 或換配色"))
    for p in panels:
        if p["type"] == "scatter" and p.get("size") and p.get("group"):
            N("建議", "編碼過多", f"子圖 {p['id']}：同時用位置、大小、顏色，請確認讀者能分辨")
    if len(panels) > 1 and not ctx.spec.get("layout"):
        N("建議", "主圖", "未指定 layout，各子圖等大；若有主要結論，建議讓主圖面積為其他子圖 1.2–1.5 倍")
    missing = has_missing_glyph(texts)
    if missing:
        N("須修正", "缺字", f"找不到字型可顯示：{missing}")
    return ctx.notes


def has_missing_glyph(texts):
    """以 matplotlib 實際的字型後備順序逐段排字，讀取缺字訊息。
    不比對字表（會漏抓未被採用的後備字型），也不靠重畫（有快取時不再發出訊息）。"""
    lost = set()
    for t in {(q[1].get_text(), q[1].get_fontweight()): q[1] for q in texts}.values():
        s = t.get_text().replace("\n", "")
        if s.isascii():
            continue
        try:
            font = fm.get_font(fm.fontManager._find_fonts_by_props(t.get_fontproperties()))
        except Exception:
            font = fm.get_font(fm.findfont(t.get_fontproperties()))
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            font.set_text(s)
        lost |= {chr(int(m[1])) for q in w if (m := re.match(r"Glyph (\d+) .*missing", str(q.message)))}
    return "".join(sorted(lost))[:20]


def caption(ctx, panels):
    """圖說草稿：只寫程式算得到的事實，結論句由使用者補。"""
    en = ctx.lang != "zh"
    out = []
    for p in panels:
        s = f"({p['id']}) {p.get('title') or (p['type'] if en else re.split('[＋／（]', TYPES[p['type']][1])[0])}"
        b = []
        if p.get("_err") and p["_err"] != "none":
            b.append((f"mean ± {ERR_EN[p['_err']]}" if en else f"數值為平均值 ± {ERR[p['_err']]}"))
        if p["type"] in ("box", "raincloud", "violin"):
            b.append("box: IQR and median; whiskers: 1.5×IQR; points: observations" if en else "箱體為四分位距與中位數，鬚線為 1.5 倍四分位距，點為原始觀測值")
        if p.get("normal") and p["type"] == "hist":
            b.append("curve: normal pdf with sample mean and SD" if en else "曲線為以樣本平均與標準差所得之常態分布，非適合度證明")
        if p["type"] == "agreement":
            b.append("lines: bias and 95% limits of agreement" if en else "實線為平均差，虛線為 95% 一致界限（平均差 ± 1.96 SD）")
        if p["type"] == "parity":
            b.append("dashed: 1:1 line" + (f"; band: ±{p['tolerance']}%" if p.get("tolerance") else "") if en else "虛線為 1:1 線" + (f"，灰帶為 ±{p['tolerance']}%" if p.get("tolerance") else ""))
        if p["type"] == "strip":
            b.append("line: median; points: observations" if en else "橫線為中位數，點為原始觀測值")
        if p.get("_band"):
            b.append("band: 95% CI of the fitted mean" if en else "色帶為迴歸平均值之 95% 信賴帶")
        if p.get("_ellipse"):
            b.append("ellipses: 95% bivariate-normal contours" if en else "橢圓為二維常態 95% 範圍")
        if p.get("_interval"):
            b.append(("error: " if en else "線段或色帶為 ") + p["_interval"])
        if p.get("_field"):
            r2 = f"（R² = {p['_r2']:.3f}）" if p.get("_r2") is not None else ""
            m = ("Scheffé 二次混合模型" if p["type"] == "ternary" else "線性迴歸平面" if p.get("fit") == "linear" else "二次反應曲面") + "配適值" + r2 if p["_field"] == "fit" else "量測點間之線性內插"
            e = (f"fitted {p.get('fit')} model" + (f" (R² = {p['_r2']:.3f})" if r2 else "")) if p["_field"] == "fit" else "linear interpolation between measurements"
            b.append(f"colour: {e}, not extrapolated; circles: measurements" if en else f"色階為{m}，未外推；圓點為量測位置")
        if p["type"] == "ternary":
            b.append("components as percentages of their sum" if en else "三成分以占合計之百分比表示")
        if p.get("_guide"):
            b.append(f"dashed lines: coordinates of {p['_guide']}" if en else f"虛線指向 {p['_guide']} 之三軸坐標值")
        if p.get("_pareto"):
            th, ks, c_, tt = p["_pareto"]
            b.append(f"sorted in descending order, total {tt}; line: cumulative percentage; dashed: {th:g}%; highlighted: {', '.join(ks)} ({c_:.1f}%)" if en else
                     f"由大到小排列，合計 {tt}；折線為累積百分比，虛線為 {th:g}%；深色為累積達 {th:g}% 之重點項目：{'、'.join(ks)}（合計 {c_:.1f}%）")
        if p.get("_resid"):
            b.append("orange lines: residuals" if en else "橘線為殘差（量測值與模型之差）")
        if p.get("_ellipsoid"):
            b.append("ellipsoids: 95% trivariate-normal regions" if en else "橢球為三維常態 95% 範圍")
        if p.get("_density"):
            b.append("joint density: " + ("bivariate normal model" if p.get("fit") else "Gaussian KDE, Scott bandwidth") if en else f"聯合機率密度以{p['_density']}計算")
        if p.get("_hdr"):
            b.append("contours enclose 50, 80 and 95% of the estimated probability" if en else "等高線分別圍出 50%、80%、95% 之估計機率")
        if p.get("_dist"):
            b.append(("curves: " + ("normal" if p.get("_theory") or p.get("fit") == "normal" else "lognormal" if p.get("fit") else "Gaussian KDE") + (" CDF" if p.get("cumulative") else "")) if en else f"曲線為{p['_dist']}")
        if p.get("_ref") is not None:
            b.append(f"dashed line: {p['_ref']:g}; percentages: estimated probability below it" if en else f"虛線為門檻 {p['_ref']:g}，括號內百分比為低於門檻之推估機率")
        if p.get("_view"):
            b.append(p["_view"].replace("仰角", "elevation").replace("、方位角", ", azimuth") if en else p["_view"])
        if p.get("_mean_line"):
            b.append("black: mean" if en else "黑色折線為平均值，灰線為個別受測體")
        ns = sorted({s_["n"] for s_ in ctx.stats if s_["子圖"] == p["id"] and s_.get("n", 0) > 1})
        if ns:
            b.append(f"n = {ns[0]}" if len(ns) == 1 else f"n = {ns[0]}–{ns[-1]}")
        ts = {s_.get("檢定") for s_ in ctx.stats if s_["子圖"] == p["id"]} - {None}
        if ts:
            nm = {"welch": "Welch t", "mannwhitney": "Mann–Whitney U", "paired_t": "paired t", "wilcoxon": "Wilcoxon signed-rank"}
            hm = any("Holm校正p" in s_ for s_ in ctx.stats if s_["子圖"] == p["id"])
            b.append("、".join(nm[t] for t in ts) + ((" test, two-sided" + (", Holm-adjusted" if hm else "")) if en else (" 雙尾檢定" + ("，Holm 校正" if hm else ""))))
        out.append(s + (("：" if not en else ": ") + ("；" if not en else "; ").join(b) if b else "") + ("。" if not en else "."))
    return "\n".join(out)


REPRO = '''# 重現圖檔用：需與 {name}_spec.json 同資料夾；dataplot.py 可放同資料夾或下列路徑
import json, sys
from pathlib import Path
here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), r"{lib}"]
import dataplot
spec = json.loads((here / "{name}_spec.json").read_text(encoding="utf-8"))
fig, axes, ctx, panels = dataplot.build(spec, spec["base_dir"])
fig.savefig(here / "{name}_repro.png", dpi=300)
'''


def deliver(spec, out, base=".", formats="pdf,png,svg", dpi=None, quiet=False):
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*Glyph.*")
        warnings.filterwarnings("ignore", message=".*constrained_layout.*")
        fig, axes, ctx, panels = build(spec, base)
        txt = json.dumps([t.get_text() for t in fig.findobj(matplotlib.text.Text)], ensure_ascii=False)
        if has_cjk(txt) and not ctx.cjk:
            raise SystemExit3("環境沒有中文字型：請以 --font 指定字型檔，或把標題、軸名、類別改為英文並另附中英對照表")
        notes = audit(fig, axes, ctx, panels)
        out = Path(out)
        out = out.with_suffix("") if out.suffix.lower() in (".png", ".pdf", ".svg", ".tif", ".tiff") else out
        out.parent.mkdir(parents=True, exist_ok=True)
        files = []
        for f in aslist(formats):
            q = Path(f"{out}.{f}")
            k = {"dpi": dpi or spec.get("dpi") or 600}
            if f in ("tif", "tiff"):
                k["pil_kwargs"] = {"compression": "tiff_lzw"}
            fig.savefig(q, **k)              # 不使用 bbox_inches="tight"：會改變實際圖寬
            files.append(str(q))
        plt.close(fig)
    cnt = {k: sum(n[0] == k for n in notes) for k in ("須修正", "待確認", "無法判定", "建議")}
    rep = {"version": VERSION, "size_mm": ctx.size, "journal": spec.get("journal", "elsevier"), "journal_status": ctx.j["status"],
           "files": files, "summary": cnt, "checks": [dict(zip(("level", "item", "message"), n)) for n in notes], "statistics": ctx.stats,
           "caption_draft": caption(ctx, panels)}
    Path(f"{out}_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    if not any(isinstance(p.get("data"), pd.DataFrame) for p in [spec, *spec["panels"]]):
        spec = {**spec, "base_dir": str(Path(base).resolve())}
        Path(f"{out}_spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
        Path(f"{out}_repro.py").write_text(REPRO.format(lib=str(Path(__file__).resolve().parent), name=out.name), encoding="utf-8")
    if not quiet:
        print(f"圖檔：{'、'.join(files)}（{ctx.size[0]:g} × {ctx.size[1]:g} mm，{spec.get('journal', 'elsevier')}）")
        print("檢核：" + "、".join(f"{k} {v}" for k, v in cnt.items()))
        for n in sorted(notes, key=lambda n: ("須修正", "待確認", "無法判定", "建議").index(n[0])):
            print(f"  [{n[0]}] {n[1]}：{n[2]}")
        print("圖說草稿：\n" + rep["caption_draft"])
    return 1 if cnt["須修正"] else 0


class SystemExit3(Exception):
    pass


# ───────────────────────── 盤點與推薦 ─────────────────────────
GOALS = {"compare": "比較各組", "trend": "看趨勢", "relation": "看兩變數關係", "distribution": "看分布", "composition": "看組成",
         "model": "評估模型預測", "agreement": "比較兩種量測法", "paired": "同一受測體前後變化", "effect": "效果量與區間", "matrix": "看矩陣型態",
         "mixture": "看三成分占比", "response": "看兩因子對結果的影響", "probability": "看機率分布", "priority": "找出重點少數項目"}


def profile(df):
    rows = []
    for c in df.columns:
        s = df[c]
        u = s.nunique(dropna=True)
        if is_num(s):
            k = "0/1" if set(s.dropna().unique()) <= {0, 1} and u == 2 else "數值（重複少值，可當分組或有序）" if u <= 8 and len(s) >= 3 * u else "數值"
        else:
            k = "日期" if s.astype(str).str.match(r"\d{4}[-/]\d{1,2}").all() else "識別碼" if u == len(s) and u > 8 else "類別"
        rows.append(dict(欄位=str(c), 判定=k, 非空=int(s.notna().sum()), 缺值=int(s.isna().sum()), 相異值=int(u),
                         範圍或類別=f"{s.min():.4g} ～ {s.max():.4g}" if is_num(s) and s.notna().any() else "、".join(map(str, uniq(s)[:6]))))
    return rows


def recommend(df, goal):
    P = profile(df)
    cat = [r["欄位"] for r in P if r["判定"] == "類別"]
    num = [r["欄位"] for r in P if r["判定"].startswith("數值")]
    n = int(df.groupby(cat[0]).size().min()) if cat else len(df)
    D = {
        "compare": [("strip", f"每組最少 {n} 筆，直接顯示原始點最誠實")] if n < 5 else [("box", f"每組最少 {n} 筆，可用四分位數"), ("bar", "讀者習慣看平均值時；基準須為 0")],
        "distribution": [("raincloud", "同時看形狀、摘要與原始點")] if n >= 20 else [("strip", f"每組最少 {n} 筆，不足以估密度"), ("box", "摘要四分位數")],
        "trend": [("line", "橫軸須有先後順序；重複量測畫誤差帶")],
        "relation": [("density2d", "點數多，避免重疊")] if len(df) > 5000 else [("scatter", "兩個連續變數；需要式子時加 fit"), ("corr", "三個以上變數先看全貌")],
        "composition": [("stacked", "各部分互斥且可加總；比較比例時加 percent")],
        "model": [("parity", "連續值：對 1:1 線"), ("confusion", "類別預測"), ("roc", "0/1 真值＋分數")],
        "agreement": [("agreement", "看偏差與一致界限；相關高不代表一致")],
        "paired": [("paired", "須有受測體編號欄")],
        "effect": [("forest", "估計值＋上下限")],
        "mixture": [("ternary", "三成分合計為 1 或 100%；有第四個數值時用 value 著色或 fill 填色")],
        "response": [("contour", "可直接讀值，論文首選"), ("surface", "強調曲面形狀時用，建議與 contour 並列")],
        "priority": [("pareto", "缺失、原因、費用排序，找出累積 80% 的項目；項目多或名稱長加 horizontal")],
        "probability": ([("dist3d", "各組機率分布並列；加 refs 可算低於門檻之機率")] if n >= 5 else [("strip", f"每組最少 {n} 筆，不足以估計分布")]) + [("kde2d", "兩變數聯合分布，可讀 50／80／95% 範圍"), ("kde3d", "強調聯合分布形狀，建議與 kde2d 並列"), ("hist", "單一變數最直接")],
        "matrix": [("heatmap", "列×欄之數值"), ("pca", "多變數降維，看分群")],
    }
    if n >= 20 and goal == "compare":
        D["compare"].append(("raincloud", "樣本足夠，可一併看分布形狀"))
    return P, D.get(goal, []), cat, num


# ───────────────────────── CLI ─────────────────────────
def panel_args(a):
    a.add_argument("--x"); a.add_argument("--y", help="多欄以逗號分隔"); a.add_argument("--group"); a.add_argument("--size"); a.add_argument("--subject")
    a.add_argument("--error-col", help="已彙整資料之誤差欄"); a.add_argument("--low"); a.add_argument("--high"); a.add_argument("--label"); a.add_argument("--error", choices=list(ERR)); a.add_argument("--fit")
    a.add_argument("--test"); a.add_argument("--pairs", help="A:B,A:C"); a.add_argument("--order"); a.add_argument("--group-order"); a.add_argument("--where")
    a.add_argument("--title"); a.add_argument("--xlabel"); a.add_argument("--ylabel"); a.add_argument("--xlim"); a.add_argument("--ylim")
    a.add_argument("--refs"); a.add_argument("--hline"); a.add_argument("--center", type=float); a.add_argument("--cmap"); a.add_argument("--bins"); a.add_argument("--tolerance")
    a.add_argument("--digits", type=int); a.add_argument("--fc"); a.add_argument("--alpha"); a.add_argument("--top"); a.add_argument("--method"); a.add_argument("--interval-label")
    a.add_argument("--z"); a.add_argument("--value", help="以顏色表示之數值欄"); a.add_argument("--zlabel"); a.add_argument("--zlim"); a.add_argument("--elev", type=float); a.add_argument("--azim", type=float)
    a.add_argument("--guide", help="ternary 引導線：label 名稱或列序號"); a.add_argument("--corner-labels"); a.add_argument("--levels", type=int); a.add_argument("--threshold", type=float, help="pareto 累積門檻，預設 80"); a.add_argument("--tick-step", type=float, help="pareto 數值軸刻度間隔")
    a.add_argument("--value-label"); a.add_argument("--color"); a.add_argument("--inside-legend"); a.add_argument("--sheet")
    for f in ("percent", "values", "hatch", "sort", "zscore", "direct", "normal", "loadings", "full", "same-scale", "xlog", "ylog", "ordered", "color-by-x", "normalize", "fill", "floor", "stems", "persp", "cumulative", "ellipsoid", "horizontal"):
        a.add_argument("--" + f, action="store_true", default=None)


def fig_args(a):
    a.add_argument("--journal", default=None, choices=list(JOURNALS)); a.add_argument("--column", choices=["single", "onehalf", "double"])
    a.add_argument("--width-mm", type=float); a.add_argument("--height-mm", type=float); a.add_argument("--palette"); a.add_argument("--color-map", help="類別=#色碼,…")
    a.add_argument("--font-size", type=float); a.add_argument("--line-width", type=float); a.add_argument("--legend", choices=["bottom", "top", "right", "none"])
    a.add_argument("--box", action="store_true", default=None); a.add_argument("--ticks", choices=["in", "out"]); a.add_argument("--lang", choices=["zh", "en"])
    a.add_argument("--formats", default="pdf,png,svg"); a.add_argument("--dpi", type=int); a.add_argument("--font", dest="font_file")


FIG_KEYS = ("journal", "column", "width_mm", "height_mm", "palette", "font_size", "line_width", "legend", "box", "ticks", "lang", "font_file")


def figopts(o):
    d = {k: getattr(o, k) for k in FIG_KEYS if getattr(o, k, None) is not None}
    if d.get("palette", "").startswith("#"):
        d["palette"] = d["palette"].split(",")
    if getattr(o, "color_map", None):
        d["color_map"] = dict(kv.split("=", 1) for kv in o.color_map.split(","))
    return d


def panelopts(o):
    skip = set(FIG_KEYS) | {"cmd", "data", "type", "types", "out", "formats", "dpi", "color_map", "inside_legend", "goal"}
    d = {k: v for k, v in vars(o).items() if k not in skip and v is not None}
    if o.inside_legend:
        d["legend"] = o.inside_legend
    return d


def cmd_palettes(out):
    fonts, cjk = setup_fonts()
    plt.rcdefaults()
    plt.rcParams.update({"font.sans-serif": fonts, "font.family": "sans-serif", "font.size": 7})
    fig, axs = plt.subplots(len(PALETTES), 4, figsize=(180 * MM, 74 * MM), layout="constrained")
    for i, (n, P) in enumerate(PALETTES.items()):
        for k, s in enumerate([None, "deutan", "protan", "grey"]):
            a = axs[i, k]
            for q, c in enumerate(P):
                v = to_rgb(c)
                if s == "grey":
                    v = [np.dot(v, [.299, .587, .114])] * 3
                elif s:
                    l = np.where(np.array(v) <= .04045, np.array(v) / 12.92, ((np.array(v) + .055) / 1.055) ** 2.4)
                    l = np.clip(np.array(CVD[s]) @ l, 0, 1)
                    v = np.where(l <= .0031308, l * 12.92, 1.055 * l ** (1 / 2.4) - .055)
                a.add_patch(Rectangle((q, 0), .92, 1, color=v))
            a.set(xlim=(0, 6), ylim=(0, 1))
            a.axis("off")
            if not i:
                a.set_title({None: "Normal", "deutan": "Deuteranopia", "protan": "Protanopia", "grey": "Greyscale"}[s], fontsize=7)
        axs[i, 0].text(-.15, .5, n, ha="right", va="center", fontsize=7)
        for m in range(2, 7):
            w = min(color_pairs(P[:m]), key=lambda t: min(t[2] / 15, t[4] / 8))
            if w[2] < 15 or w[4] < 8:
                m -= 1
                break
        print(f"{n}: 前 {m} 色任兩色可分辨（一般視覺 ≥15、色覺缺陷 ≥8，OKLab×100）；超過者須加形狀、線型或網紋")
    fig.savefig(out if str(out).endswith(".png") else f"{out}.png", dpi=300)
    plt.close(fig)


def cmd_colors(path, top):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    im.thumbnail((500, 500))
    A = np.asarray(im).reshape(-1, 3)
    q = (A // 24).astype(int)
    key = q[:, 0] * 121 + q[:, 1] * 11 + q[:, 2]
    res = []
    for k in np.unique(key):
        m = key == k
        res.append((m.mean(), A[m].mean(0)))
    res.sort(key=lambda t: -t[0])
    keep = []
    for s, c in res:
        h = to_hex(c / 255)
        L, a_, b_ = oklab(h)
        kind = "中性（背景、文字或格線）" if math.hypot(a_, b_) < 4 else "彩色"
        if kind == "彩色" and s < .0008:
            continue
        if all(np.linalg.norm(oklab(h) - oklab(x[1])) > 9 for x in keep):
            keep.append((s, h.upper(), kind))
        if len(keep) >= top:
            break
    print("由參考圖取得之主色（反鋸齒會產生中間色，請挑選後再用）：")
    for s, h, k in keep:
        print(f"  {h}  {s * 100:5.1f}%  {k}")
    print("只取配色與版式，不從圖中讀取數值、文字或統計結果。")
    return keep


def cmd_sample(folder):
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    r = np.random.default_rng(7)
    rows = [(m, a, round(r.normal(b * f, 1.3), 2)) for m, b in (("對照組", 34), ("飛灰20%", 31), ("爐石40%", 33)) for a, f in ((7, .68), (28, 1), (56, 1.12), (91, 1.17)) for _ in range(5)]
    pd.DataFrame(rows, columns=["配比", "齡期 (天)", "抗壓強度 (MPa)"]).to_csv(d / "strength.csv", index=False, encoding="utf-8-sig")
    rows = [(p, round(v, 1)) for p, mu, sd in (("A廠", 180, 14), ("B廠", 172, 20), ("C廠", 186, 10)) for v in r.normal(mu, sd, 45)]
    pd.DataFrame(rows, columns=["供料廠", "坍度 (mm)"]).to_csv(d / "slump.csv", index=False, encoding="utf-8-sig")
    wc = r.uniform(.38, .65, 60)
    f = 92 * np.exp(-2.05 * wc) + r.normal(0, 1.6, 60)
    sl = 60 + 250 * (wc - .35) + r.normal(0, 14, 60)
    pd.DataFrame({"水膠比": wc.round(3), "坍度 (mm)": sl.round(0), "單位重 (kg/m³)": (2440 - 180 * wc + r.normal(0, 9, 60)).round(0), "28天強度 (MPa)": f.round(1),
                  "預測強度 (MPa)": (f + r.normal(.3, 1.9, 60)).round(1), "類型": np.where(wc < .5, "低水膠比", "高水膠比")}).to_csv(d / "mix.csv", index=False, encoding="utf-8-sig")
    rows = [(f"試體{i + 1:02d}", c, round(b + dlt, 2)) for i in range(12) for b in [r.normal(4.1, .4)] for c, dlt in (("養護前", 0), ("養護後", r.normal(.55, .22)))]
    pd.DataFrame(rows, columns=["試體", "條件", "抗彎強度 (MPa)"]).to_csv(d / "paired.csv", index=False, encoding="utf-8-sig")
    comp = {"對照組": (300, 0, 0), "飛灰20%": (240, 60, 0), "爐石40%": (180, 0, 120), "三成分": (165, 45, 90)}
    pd.DataFrame([(k, n, v) for k, t in comp.items() for n, v in zip(("水泥", "飛灰", "爐石粉"), t)], columns=["配比", "材料", "用量 (kg/m³)"]).to_csv(d / "binder.csv", index=False, encoding="utf-8-sig")
    q = r.dirichlet((3.2, 1.6, 1.8), 30) * 100
    q = np.vstack([q, [[90, 5, 5], [30, 60, 10], [25, 10, 65]]])
    a_, b_, c_ = q.T / 100
    st = 42 * a_ + 18 * b_ + 30 * c_ + 26 * a_ * b_ + 48 * a_ * c_ + r.normal(0, 1, len(q))
    t = pd.DataFrame({"編號": [f"T{i + 1:02d}" for i in range(len(q))], "水泥": q[:, 0].round(1), "飛灰": q[:, 1].round(1)})
    t["爐石粉"] = (100 - t["水泥"] - t["飛灰"]).round(1)
    t["28天強度 (MPa)"], t["系列"] = st.round(1), np.where(a_ >= .5, "水泥為主", "高摻料")
    t.to_csv(d / "ternary.csv", index=False, encoding="utf-8-sig")
    X, Y = (v.ravel() for v in np.meshgrid([.38, .43, .48, .53, .58], [36, 40, 44, 48, 52]))
    pd.DataFrame({"水膠比": X, "砂率 (%)": Y, "坍流度 (mm)": (560 + 700 * (X - .48) - 1.1 * (Y - 45) ** 2 + 9 * (X - .48) * (Y - 45) * 10 + r.normal(0, 7, 25)).round(0)}).to_csv(d / "response.csv", index=False, encoding="utf-8-sig")
    h = np.arange(0, 97, 4)
    pd.DataFrame([(k, dp, round(25 + pk * (k / 30) * np.exp(1 - k / 30) + r.normal(0, .3), 1)) for dp, pk in ((0, 14), (0.5, 27), (1.0, 34), (1.5, 29), (2.0, 17)) for k in h], columns=["時間 (h)", "深度 (m)", "溫度 (°C)"]).to_csv(d / "temperature.csv", index=False, encoding="utf-8-sig")
    rows = [(g_, round(sl_, 0), round(m_ + 1.0 * s_ * z_, 1)) for g_, m_, s_, ms in (("210級", 25.6, 2.6, 180), ("280級", 33.8, 3.0, 175), ("350級", 41.5, 3.6, 165)) for sl_, z_ in ((ms + 14 * a_, -.45 * a_ + .893 * b_) for a_, b_ in r.normal(size=(100, 2)))]
    pd.DataFrame(rows, columns=["強度等級", "坍度 (mm)", "28天強度 (MPa)"]).to_csv(d / "production.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame({"方案": ["甲", "乙", "丙"], "平均強度 (MPa)": [32.0, 34.0, 36.0], "標準差": [2.0, 3.5, 5.0]}).to_csv(d / "design.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame({"缺失項目": ["裂縫", "其他", "蜂窩", "保護層不足", "表面氣孔", "尺寸偏差", "冷縫", "露筋"], "件數": [38, 9, 64, 27, 15, 11, 7, 5],
                  "改善費用 (千元)": [210, 24, 96, 175, 12, 38, 88, 46]}).to_csv(d / "defects.csv", index=False, encoding="utf-8-sig")
    print(f"已產生 11 份模擬資料（固定種子 7，非試驗結果）於 {d}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("inspect"); a.add_argument("data"); a.add_argument("--goal", choices=list(GOALS)); a.add_argument("--sheet")
    a = sp.add_parser("plot"); a.add_argument("data"); a.add_argument("--type", required=True); a.add_argument("-o", "--out", default="figure"); panel_args(a); fig_args(a)
    a = sp.add_parser("candidates"); a.add_argument("data"); a.add_argument("--types", required=True); a.add_argument("-o", "--out", default="candidates"); panel_args(a); fig_args(a)
    a = sp.add_parser("compose"); a.add_argument("spec"); a.add_argument("-o", "--out", default="figure"); fig_args(a)
    a = sp.add_parser("palettes"); a.add_argument("-o", "--out", default="palettes")
    a = sp.add_parser("colors"); a.add_argument("image"); a.add_argument("--top", type=int, default=8)
    a = sp.add_parser("sample"); a.add_argument("folder", nargs="?", default="samples")
    sp.add_parser("types"); sp.add_parser("journals")
    try:
        o = ap.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code in (0, None) else 2
    try:
        if o.cmd == "inspect":
            df = read_table(o.data, o.sheet)
            P, R, cat, num = recommend(df, o.goal)
            print(f"{len(df)} 列 × {len(df.columns)} 欄；完全重複列 {int(df.duplicated().sum())}")
            for r in P:
                print("  " + "｜".join(f"{k} {v}" for k, v in r.items()))
            if cat:
                print("各類別筆數：" + "；".join(f"{c}：" + "、".join(f"{k}={v}" for k, v in df[c].value_counts(sort=False).items()) for c in cat[:3]))
            if o.goal:
                print(f"目的「{GOALS[o.goal]}」建議：")
                for t, why in R:
                    print(f"  {t}（{TYPES[t][1]}）：{why}；欄位 {TYPES[t][3]}")
            else:
                print("尚未指定目的，請先確認要回答的問題：" + "、".join(f"{k}={v}" for k, v in GOALS.items()))
        elif o.cmd == "plot":
            spec = {**figopts(o), "panels": [{"id": "a", "type": o.type, "data": o.data, **panelopts(o)}]}
            return deliver(spec, o.out, ".", o.formats, o.dpi)
        elif o.cmd == "candidates":
            ts, code = aslist(o.types), 0
            for t in ts:
                spec = {**figopts(o), "panels": [{"id": "a", "type": t, "data": o.data, **panelopts(o)}]}
                try:
                    c = deliver(spec, f"{o.out}_{t}", ".", "png", o.dpi or 200, True)
                    print(f"{t}（{TYPES[t][1]}）→ {o.out}_{t}.png" + ("（有須修正項目，見報告）" if c else ""))
                except PlotError as e:
                    code = 2
                    print(f"{t}：無法繪製，{e}")
            return code
        elif o.cmd == "compose":
            q = Path(o.spec)
            if not q.exists():
                raise PlotError(f"找不到規格檔：{q}")
            spec = {**json.loads(q.read_text(encoding="utf-8-sig")), **figopts(o)}
            b = spec.pop("base_dir", None)
            return deliver(spec, o.out, b if b and Path(b).is_dir() else q.parent, o.formats, o.dpi)
        elif o.cmd == "palettes":
            cmd_palettes(o.out)
        elif o.cmd == "colors":
            cmd_colors(o.image, o.top)
        elif o.cmd == "sample":
            cmd_sample(o.folder)
        elif o.cmd == "types":
            for k, v in TYPES.items():
                print(f"{k:10s} {v[1]}｜{GOALS.get(v[2], v[2])}｜{v[3]}")
        elif o.cmd == "journals":
            for k, v in JOURNALS.items():
                print(f"{k:9s} 寬 {v['widths']} mm｜高 ≤ {v['max_h'] or '未載'}｜字級 {v['fmin']}–{v['fmax'] or '未載'} pt｜{v['status']}")
    except SystemExit3 as e:
        print(f"錯誤（缺中文字型）：{e}")
        return 3
    except (PlotError, KeyError, ValueError, TypeError, json.JSONDecodeError) as e:
        print(f"錯誤：{type(e).__name__ if not isinstance(e, PlotError) else ''}{e}")
        return 2
    return 0


def run(cmdline):
    """沙盒入口：run("plot data.csv --type box --y 強度 -o fig")，回傳結束碼。"""
    return main(shlex.split(cmdline))


if __name__ == "__main__":
    sys.exit(main())
