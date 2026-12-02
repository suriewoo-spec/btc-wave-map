"""Shared plumbing: data snapshot, market build, count snapshots for a parameter grid."""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import data as D
from .backtest import build_market
from .precompute import closed, daily_trend, snapshots

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report"
TRAIN_START = pd.Timestamp("2019-09-01", tz="UTC")
TRAIN_END = pd.Timestamp("2023-01-01", tz="UTC")  # exclusive
GRID_BASE = (2.0, 3.0, 4.5)
GRID_N = (8, 11, 13)
GRID_MAXSTOP = (0.05, 0.08, 0.12)
GRID_X = (3, 4, 5)
ASOF_FILE = ROOT / "data" / "asof.json"


def load_frozen_data():
    """Use one fixed data snapshot for all research runs (recorded in data/asof.json)."""
    d = D.load_all(update=False)
    if ASOF_FILE.exists():
        asof = pd.Timestamp(json.loads(ASOF_FILE.read_text())["asof"])
    else:
        asof = pd.Timestamp.utcnow().floor("h")
        ASOF_FILE.write_text(json.dumps({"asof": str(asof)}))
    h1 = closed(d["1h"], asof)
    h4 = closed(d["4h"], asof)
    d1 = d["1d"][d["1d"].index + pd.Timedelta("1D") <= asof]
    fund = d["funding"][d["funding"].index <= asof]
    return h1, h4, d1, fund, asof


def _snap_job(args):
    base, N = args
    h1, h4, d1, fund, asof = load_frozen_data()
    s4 = snapshots(h4, base, N, "4h")
    sd = snapshots(d1, base, N, "1d")
    return base, N


def precompute_grid(grid=None, workers=6):
    grid = grid or [(b, n) for b in GRID_BASE for n in GRID_N]
    with ProcessPoolExecutor(workers) as ex:
        for b, n in ex.map(_snap_job, grid):
            print("snapshots ready", b, n, flush=True)


def get_snaps(h4, d1, base, N):
    s4 = snapshots(h4, base, N, "4h")
    sd = snapshots(d1, base, N, "1d")
    return s4, daily_trend(sd), sd


def bar_range(h1, start, end):
    j0 = int(np.searchsorted(h1.index, start))
    j1 = int(np.searchsorted(h1.index, end))
    return j0, j1


def context():
    h1, h4, d1, fund, asof = load_frozen_data()
    m = build_market(h1, h4, d1, fund)
    return h1, h4, d1, fund, asof, m
