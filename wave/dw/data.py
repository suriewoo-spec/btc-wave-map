"""Daily/weekly frames + cached causal count snapshots (v2 counter, base 2.0, N 13, K 5) for dw."""
from __future__ import annotations

import pandas as pd

from ..v3.data import btc_frames, coin_frames
from ..v3.degrees import degree_start, snapshots_deg
from .engine import DCtx

BASE, N = 2.0, 13
BTC_START = pd.Timestamp("2014-01-01", tz="UTC")


def load_ctx(sym="BTCUSDT"):
    if sym == "BTCUSDT":
        fr, ts = btc_frames(), BTC_START
    else:
        fr = coin_frames(sym)
        ts = fr["perp_start"] + pd.Timedelta("14D")
    sd = snapshots_deg(fr["d1"], BASE, N, f"{sym}_1d", degree_start(fr, "1d", ts, pd.Timedelta("10D")))
    sw = snapshots_deg(fr["w1"], BASE, N, f"{sym}_1w", degree_start(fr, "1w", ts, pd.Timedelta("10D")))
    ctx = DCtx(fr["d1"], fr["w1"], sd, sw, fr["fund"])
    return ctx, fr, ts
