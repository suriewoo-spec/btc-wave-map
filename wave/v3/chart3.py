"""Nested multi-degree count charts: one panel per degree (1w, 1d, 4h, 1h) with the count that
the best multi-degree scenario picked at that degree."""
from __future__ import annotations

import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from .nest import DEG_ORDER  # noqa: E402

KEYS = {"1w": "w1", "1d": "d1", "4h": "h4", "1h": "h1"}
SPAN = {"1w": 160, "1d": 220, "4h": 260, "1h": 260}
NAME = {"1w": "Weekly", "1d": "Daily", "4h": "4h", "1h": "1h"}


def plot_nested(frames, scenario, now: pd.Timestamp, path, title):
    fig, axes = plt.subplots(4, 1, figsize=(11, 14))
    chain = scenario["chain"]
    for ax, g, I in zip(axes, DEG_ORDER, chain):
        df = frames[KEYS[g]]
        df = df[df.index < now]
        start_bar = len(df) - SPAN[g]
        if I is not None:
            start_bar = min(start_bar, I.c.idx[0] - 10)
        start_bar = max(0, start_bar)
        sub = df.iloc[start_bar:]
        ax.plot(sub.index, sub["close"], color="#555", lw=0.8)
        ax.fill_between(sub.index, sub["low"], sub["high"], color="#bbb", alpha=0.4, lw=0)
        ax.set_yscale("log")
        if I is not None:
            c = I.c
            xs = [df.index[b] for b in c.idx]
            ys = [math.exp(v) for v in c.logp]
            col = "tab:green" if c.next_dir > 0 else "tab:red"
            ax.plot(xs, ys, color=col, lw=1.8, marker="o", ms=4)
            for x, y, lab in zip(xs, ys, c.labels):
                ax.annotate(lab, (x, y), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=9,
                            color=col, fontweight="bold")
            ax.axhline(math.exp(c.invalidation), color=col, ls=":", lw=1)
            for nm, v in c.targets[:3]:
                ax.axhline(math.exp(v), color="tab:blue", ls="--", lw=0.6, alpha=0.6)
            ttl = (f"{NAME[g]}: {c.sub} ({'live' if c.live else 'complete'}) · next {'up' if c.next_dir > 0 else 'down'}"
                   f" · invalidation {math.exp(c.invalidation):,.0f} · score {c.score:.0f}")
        else:
            ttl = f"{NAME[g]}: no count"
        ax.set_title(ttl, fontsize=10, loc="left")
        ax.grid(alpha=0.3)
    n = scenario.get("nest", [0, 0, 0])
    fig.suptitle(f"{title}\nnesting 1w-1d {n[0]:+.0f} · 1d-4h {n[1]:+.0f} · 4h-1h {n[2]:+.0f} · scenario score "
                 f"{scenario['score']:.1f}", fontsize=11)
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)
