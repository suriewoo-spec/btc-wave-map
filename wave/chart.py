"""Charts of labelled counts as known at a given bar (with the later path shown faded)."""
from __future__ import annotations

import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

COLORS = ["#d62728", "#1f77b4", "#2ca02c", "#9467bd", "#ff7f0e"]


def draw_counts(ax, df, k, counts, before=360, after=0, ncount=3, title="", levels=None):
    a = max(0, k - before)
    b = min(len(df) - 1, k + after)
    x = df.index
    ax.plot(x[a:k + 1], df["close"].values[a:k + 1], color="black", lw=0.8)
    ax.fill_between(x[a:k + 1], df["low"].values[a:k + 1], df["high"].values[a:k + 1], color="grey", alpha=0.25, lw=0)
    if b > k:
        ax.plot(x[k:b + 1], df["close"].values[k:b + 1], color="grey", lw=0.8, alpha=0.6, ls="-",
                label="이후 실제 가격(당시엔 몰랐음)")
        ax.axvline(x[k], color="grey", ls=":", lw=1)
    for i, c in enumerate(counts[:ncount]):
        col = COLORS[i % len(COLORS)]
        xs = [x[j] for j in c.idx if j >= 0]
        ys = [math.exp(p) for p in c.logp]
        ax.plot(xs, ys, color=col, lw=2.2 - 0.5 * i, alpha=0.9 - 0.15 * i, ls="-" if i == 0 else "--",
                label=f"#{i + 1} {c.sub} (점수 {c.score:.0f}, 다음 {'상승' if c.next_dir > 0 else '하락'})")
        for lab, xx, yy, p_prev in zip(c.labels, xs, ys, [None] + ys[:-1]):
            up = p_prev is None or yy >= p_prev
            ax.annotate(lab, (xx, yy), xytext=(0, 8 if up else -14), textcoords="offset points", ha="center",
                        color=col, fontsize=9, fontweight="bold")
        if i == 0:
            ax.axhline(math.exp(c.invalidation), color=col, ls=":", lw=1)
            ax.annotate(f"무효화 {math.exp(c.invalidation):,.0f}", (x[a], math.exp(c.invalidation)), color=col, fontsize=8,
                        xytext=(2, 2), textcoords="offset points")
            for name, tv in c.targets[:3]:
                ax.axhline(math.exp(tv), color=col, ls="-.", lw=0.6, alpha=0.6)
                ax.annotate(f"{name} {math.exp(tv):,.0f}", (x[min(b, len(x) - 1)], math.exp(tv)), color=col,
                            fontsize=7, ha="right", xytext=(-2, 2), textcoords="offset points")
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%y-%m-%d"))
    ax.set_title(title, fontsize=11)
    ax.legend(fontsize=7, loc="best")
    ax.grid(alpha=0.25)


def set_korean_font():
    from matplotlib import font_manager
    for name in ("AppleGothic", "Apple SD Gothic Neo", "NanumGothic", "Malgun Gothic"):
        if any(name == f.name for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False
