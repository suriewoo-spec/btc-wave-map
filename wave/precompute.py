"""As-of count snapshots. Counts at bar t use only bars <= t (zigzag is causal), so a
single forward pass gives exactly what would have been known live at every 4h/daily close.
Snapshots are cached to data/counts_*.pkl.
"""
from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from .counter import top_counts
from .zigzag import multi_zigzag

CACHE = Path(__file__).resolve().parent.parent / "data"
LEVEL_MULTS = (1.0, 1.8, 3.2)  # multi-sensitivity stack relative to the base ATR multiple
K = 5


def mults(base):
    return tuple(round(base * m, 3) for m in LEVEL_MULTS)


def closed(df: pd.DataFrame, now=None) -> pd.DataFrame:
    """Drop the still-forming last bar(s)."""
    now = now or pd.Timestamp.utcnow()
    if "close_time" in df.columns:
        return df[df["close_time"] < now]
    step = df.index[-1] - df.index[-2]
    return df[df.index + step <= now]


def snapshots(df: pd.DataFrame, base: float, N: int, tag: str, start: int = 300, use_cache=True):
    """List (len(df)) of top-K count lists; None before `start`."""
    path = CACHE / f"counts_{tag}_b{base}_N{N}_{len(df)}_{df.index[-1]:%Y%m%d%H}.pkl"
    if use_cache and path.exists():
        with open(path, "rb") as f:
            return pickle.load(f)
    zzs = multi_zigzag(df, mults(base))
    out = [None] * len(df)
    for t in range(start, len(df)):
        out[t] = top_counts(zzs, t, N=N, K=K)[0]
    if use_cache:
        with open(path, "wb") as f:
            pickle.dump(out, f)
    return out


def daily_trend(snaps_d):
    """Higher-degree trend per daily bar = implied next direction of the top daily count."""
    tr = np.zeros(len(snaps_d), dtype=np.int64)
    for i, s in enumerate(snaps_d):
        if s:
            tr[i] = s[0].next_dir
    return tr
