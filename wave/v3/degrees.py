"""Causal per-degree count snapshots (engine v2 counter on each timeframe).

Each degree (1w, 1d, 4h, 1h) is counted on its OWN bars with the v2 counter (4-level ATR
zigzag stack, sub-structure check one zigzag level down, NEoWave rules). The snapshot at bar
k = top-K counts known at the close of bar k (zigzag is a single forward pass, so nothing after
k is used). 1h counts are recomputed at EVERY 1h close (about 7 ms per bar, so no 4h-only
shortcut was needed). Cached to data/v3/counts3_*.pkl.
"""
from __future__ import annotations

import pickle

import numpy as np
import pandas as pd

from ..counter_v2 import counter_for
from .data import V3DATA

DEGREES = ("1w", "1d", "4h", "1h")
STEP = {"1w": pd.Timedelta("7D"), "1d": pd.Timedelta("1D"), "4h": pd.Timedelta("4h"), "1h": pd.Timedelta("1h")}
MIN_START = {"1w": 40, "1d": 60, "4h": 120, "1h": 300}
K3 = 5


def snapshots_deg(df: pd.DataFrame, base: float, N: int, tag: str, start: int, K: int = K3, use_cache=True):
    start = max(start, 0)
    path = V3DATA / (f"counts3_{tag}_b{base}_N{N}_K{K}_s{start}_{len(df)}_"
                     f"{df.index[0]:%Y%m%d}_{df.index[-1]:%Y%m%d%H}.pkl")
    if use_cache and path.exists():
        with open(path, "rb") as f:
            return pickle.load(f)
    cv = counter_for(df, base)
    out = [None] * len(df)
    for t in range(start, len(df)):
        out[t] = cv.top_counts(t, N=N, K=K)[0]
    if use_cache:
        V3DATA.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(out, f)
    return out


def closed_index(frame_index: pd.DatetimeIndex, step: pd.Timedelta, close_times_ns: np.ndarray) -> np.ndarray:
    """For each time (ns, e.g. 1h-bar CLOSE times) the index of the latest bar of `frame`
    whose close (open + step) is <= that time; -1 if none."""
    c = (frame_index + step).values.astype("datetime64[ns]").astype(np.int64)
    return np.searchsorted(c, close_times_ns, side="right") - 1


def degree_start(frames: dict, deg: str, trade_start: pd.Timestamp, warm=pd.Timedelta("0D")) -> int:
    """First bar to snapshot: the bar in use at trade_start - warm (never before MIN_START)."""
    df = frames[{"1w": "w1", "1d": "d1", "4h": "h4", "1h": "h1"}[deg]]
    i = int(np.searchsorted(df.index, trade_start - warm - STEP[deg])) - 1
    return max(MIN_START[deg], i)


def all_snapshots(frames: dict, base: float, N: int, trade_start: pd.Timestamp, tag: str):
    out = {}
    for deg, key in (("1w", "w1"), ("1d", "d1"), ("4h", "h4"), ("1h", "h1")):
        st = degree_start(frames, deg, trade_start, pd.Timedelta("10D"))
        out[deg] = snapshots_deg(frames[key], base, N, f"{tag}_{deg}", st)
    return out
