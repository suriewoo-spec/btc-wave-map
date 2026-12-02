"""Causal multi-sensitivity ZigZag on log prices (monowave/pivot detection).

A pivot becomes *known* only at the bar where price has reversed from the running
extreme by more than `threshold` (log units). We record that bar index as `known`.
No future bar is ever used: the algorithm is a single forward pass.

threshold(t) = mult * ATR_log(t), where ATR_log is a Wilder ATR of log prices
(so the threshold adapts to volatility and is measured on a log scale, MW-9).
Optionally a fixed percentage threshold can be used (`pct`).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


def atr_log(df: pd.DataFrame, period: int = 30) -> np.ndarray:
    h, l, c = np.log(df["high"].values), np.log(df["low"].values), np.log(df["close"].values)
    pc = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum.reduce([h - l, np.abs(h - pc), np.abs(l - pc)])
    out = np.empty_like(tr)
    out[0] = tr[0]
    a = 1.0 / period
    for i in range(1, len(tr)):
        out[i] = out[i - 1] + a * (tr[i] - out[i - 1])
    return out


@dataclass
class ZigZag:
    """Result of a causal zigzag pass.

    piv_idx/piv_price/piv_type/piv_known : confirmed pivots in time order
    live_idx/live_price/live_type        : per bar, the running (unconfirmed) extreme
                                           of the current leg as known at that bar's close
    n_known                              : per bar, number of pivots known at that bar's close
    """
    piv_idx: np.ndarray
    piv_price: np.ndarray
    piv_type: np.ndarray
    piv_known: np.ndarray
    live_idx: np.ndarray
    live_price: np.ndarray
    live_type: np.ndarray
    n_known: np.ndarray


def zigzag(high_log: np.ndarray, low_log: np.ndarray, thr: np.ndarray) -> ZigZag:
    n = len(high_log)
    piv_idx, piv_price, piv_type, piv_known = [], [], [], []
    live_idx = np.zeros(n, dtype=np.int64)
    live_price = np.zeros(n)
    live_type = np.zeros(n, dtype=np.int64)
    n_known = np.zeros(n, dtype=np.int64)

    # initial direction: undecided; track both extremes until a threshold move
    hi_i, hi_p, lo_i, lo_p = 0, high_log[0], 0, low_log[0]
    direction = 0  # +1 = current leg up (tracking a high), -1 = leg down
    ext_i, ext_p = 0, 0.0
    for t in range(n):
        h, l, th = high_log[t], low_log[t], thr[t]
        if direction == 0:
            if h > hi_p:
                hi_i, hi_p = t, h
            if l < lo_p:
                lo_i, lo_p = t, l
            if hi_p - lo_p > th:
                if hi_i > lo_i:  # moved up from the low: low is first pivot
                    piv_idx.append(lo_i); piv_price.append(lo_p); piv_type.append(-1); piv_known.append(t)
                    direction, ext_i, ext_p = 1, hi_i, hi_p
                else:
                    piv_idx.append(hi_i); piv_price.append(hi_p); piv_type.append(1); piv_known.append(t)
                    direction, ext_i, ext_p = -1, lo_i, lo_p
            live_idx[t], live_price[t], live_type[t] = (hi_i, hi_p, 1) if hi_i >= lo_i else (lo_i, lo_p, -1)
        elif direction == 1:
            # conservative intrabar order: test reversal against the existing extreme first
            if ext_p - l > th:
                piv_idx.append(ext_i); piv_price.append(ext_p); piv_type.append(1); piv_known.append(t)
                direction, ext_i, ext_p = -1, t, l
            elif h > ext_p:
                ext_i, ext_p = t, h
            live_idx[t], live_price[t], live_type[t] = ext_i, ext_p, direction
        else:
            if h - ext_p > th:
                piv_idx.append(ext_i); piv_price.append(ext_p); piv_type.append(-1); piv_known.append(t)
                direction, ext_i, ext_p = 1, t, h
            elif l < ext_p:
                ext_i, ext_p = t, l
            live_idx[t], live_price[t], live_type[t] = ext_i, ext_p, direction
        n_known[t] = len(piv_idx)
    return ZigZag(np.array(piv_idx, dtype=np.int64), np.array(piv_price), np.array(piv_type, dtype=np.int64),
                  np.array(piv_known, dtype=np.int64), live_idx, live_price, live_type, n_known)


def multi_zigzag(df: pd.DataFrame, mults=(3.0, 5.4, 9.6), atr_period: int = 30, pct=None):
    """Run several sensitivities. Returns list of ZigZag (fine -> coarse)."""
    hl, ll = np.log(df["high"].values), np.log(df["low"].values)
    out = []
    if pct is not None:
        for p in pct:
            out.append(zigzag(hl, ll, np.full(len(df), np.log1p(p))))
        return out
    a = atr_log(df, atr_period)
    for m in mults:
        out.append(zigzag(hl, ll, m * a))
    return out
