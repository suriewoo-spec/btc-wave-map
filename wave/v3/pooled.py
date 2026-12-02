"""Pooled (multi-coin) metrics for the v3 holdout: equal-weight book, pooled random control."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .. import backtest as B


def coin_equity(m, trades, j0, j1, index):
    eq, _ = B.equity_curve(m, trades, j0, j1)
    return pd.Series(eq, index=index[j0:j1])


def ew_book(curves: dict, start=None, end=None):
    """curves: coin -> hourly equity Series (starts at 1). Equal-weight sleeves, no rebalancing,
    cash (1.0) before a coin's period starts, last value carried after it ends."""
    idx = pd.DatetimeIndex(sorted(set().union(*[c.index for c in curves.values()])))
    if start is not None:
        idx = idx[idx >= start]
    if end is not None:
        idx = idx[idx < end]
    cols = []
    for c in curves.values():
        s = c.reindex(idx).ffill().fillna(1.0)
        cols.append(s.values)
    eq = np.mean(cols, axis=0)
    return pd.Series(eq, index=idx)


def book_stats(eq: pd.Series):
    v = eq.values
    peak = np.maximum.accumulate(v)
    dd = float((1 - v / peak).max())
    years = (eq.index[-1] - eq.index[0]).total_seconds() / (365.25 * 86400)
    cagr = float(v[-1] ** (1 / years) - 1) if v[-1] > 0 and years > 0 else -1.0
    d = eq.resample("1D").last().dropna().values
    r = np.diff(d) / d[:-1]
    sharpe = float(r.mean() / r.std() * math.sqrt(365)) if len(r) > 2 and r.std() > 0 else float("nan")
    return dict(maxdd=dd, cagr=cagr, total=float(v[-1] - 1), sharpe=sharpe)


def pooled_trade_stats(trades):
    pnl = np.array([t["pnl"] for t in trades]) if trades else np.array([])
    if not len(pnl):
        return dict(trades=0, exp_pct=float("nan"), pf=float("nan"), win_rate=float("nan"))
    g, l = pnl[pnl > 0].sum(), -pnl[pnl <= 0].sum()
    return dict(trades=int(len(pnl)), exp_pct=float(pnl.mean()), pf=float(g / l) if l > 0 else float("inf"),
                win_rate=float((pnl > 0).mean()), avg_R=float(np.mean([t["R"] for t in trades])))


def random_matrix(m, trades, j0, j1, runs=500, seed=11):
    """runs x len(trades) pnl of random entries (same dir, stop/TP distances, management)."""
    rng = np.random.default_rng(seed)
    out = np.full((runs, len(trades)), np.nan)
    lo_, hi_ = j0, max(j0 + 1, min(j1, len(m.o) - 2) - 1)
    for r in range(runs):
        for i, t in enumerate(trades):
            for _ in range(20):
                e = int(rng.integers(lo_, hi_))
                en = m.o[e]
                d = t["dir"]
                res = B.simulate_trade(m, e, d, en * (1 - d * t["risk"]), en * (1 + d * t["tp1_dist"]),
                                       en * (1 + d * t["tp2_dist"]), be=t["be"])
                if res is not None:
                    out[r, i] = res["pnl"]
                    break
    return out


def pct_rank(dist, actual):
    dist = dist[~np.isnan(dist)]
    return float((dist < actual).mean() * 100) if len(dist) else float("nan")
