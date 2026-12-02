"""Engine v2 plumbing: causal count snapshots, TRAIN/HOLDOUT contexts, engine-agnostic hooks."""
from __future__ import annotations

import hashlib
import json
import pickle
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from .backtest import build_market
from .counter_v2 import counter_for
from .patterns_v2 import CORRECTIVE_COMPLEX
from .precompute import K, daily_trend

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data"
REPORT = ROOT / "report"
V2_CFG_EXTRA = {"corr_kinds": CORRECTIVE_COMPLEX}


def snapshots_v2(df: pd.DataFrame, base: float, N: int, tag: str, start: int = 300, use_cache=True):
    path = CACHE / f"counts2_{tag}_b{base}_N{N}_{len(df)}_{df.index[0]:%Y%m%d}_{df.index[-1]:%Y%m%d%H}.pkl"
    if use_cache and path.exists():
        with open(path, "rb") as f:
            return pickle.load(f)
    cv = counter_for(df, base)
    out = [None] * len(df)
    for t in range(start, len(df)):
        out[t] = cv.top_counts(t, N=N, K=K)[0]
    if use_cache:
        with open(path, "wb") as f:
            pickle.dump(out, f)
    return out


def get_snaps_v2(h4, d1, base, N, tag4="4h", tagd="1d"):
    s4 = snapshots_v2(h4, base, N, tag4)
    sd = snapshots_v2(d1, base, N, tagd)
    return s4, daily_trend(sd), sd


def param_hash(P: dict) -> str:
    core = {k: P[k] for k in sorted(P) if k not in ("selected_on", "data_asof", "frozen_utc", "hash")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ holdout (Bitstamp spot)
def holdout_context():
    from .data_bitstamp import HOLDOUT_END, load_holdout
    h1, h4 = load_holdout(update=False)
    h1 = h1[["open", "high", "low", "close", "volume"]]
    h4 = h4[["open", "high", "low", "close", "volume"]]
    d1 = pd.read_parquet(CACHE / "bitstamp_btcusd_1d.parquet")
    d1 = d1[d1.index + pd.Timedelta("1D") <= HOLDOUT_END]  # only days closed before holdout end
    fund = pd.DataFrame({"rate": pd.Series(dtype=float)}, index=pd.DatetimeIndex([], tz="UTC"))
    m = build_market(h1, h4, d1, fund)
    return h1, h4, d1, fund, m


def _job(args):
    kind, base, N = args
    if kind == "train":
        from .pipeline import load_frozen_data
        h1, h4, d1, fund, asof = load_frozen_data()
        snapshots_v2(h4, base, N, "4h")
        snapshots_v2(d1, base, N, "1d")
    return kind, base, N


def precompute_v2(grid, workers=8):
    with ProcessPoolExecutor(workers) as ex:
        for r in ex.map(_job, grid):
            print("v2 snapshots ready", r, flush=True)
