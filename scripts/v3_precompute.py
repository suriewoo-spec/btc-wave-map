"""Per-degree causal count snapshots for engine v3 (BTC and/or holdout coins).

usage: v3_precompute.py BTCUSDT [ETHUSDT ...] [--v2]   (--v2: also v2 4h/1d snapshots for the
v2 comparison on holdout coins). Counting only: no backtest, no results.
"""
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd  # noqa: E402

from wave.counter_v2 import counter_for  # noqa: E402
from wave.v3.data import V3DATA, btc_long_frames, coin_frames  # noqa: E402
from wave.v3.degrees import K3, degree_start, snapshots_deg  # noqa: E402

BASE, N = 2.0, 13  # v2 frozen counter settings, reused for every degree (not re-tuned)
KEYS = {"1w": "w1", "1d": "d1", "4h": "h4", "1h": "h1"}
CHUNKS = 8


def frames_for(sym):
    return btc_long_frames() if sym == "BTCUSDT" else coin_frames(sym)


def trade_start(sym, fr):
    if sym == "BTCUSDT":
        return pd.Timestamp("2014-01-01", tz="UTC")
    return fr["perp_start"] + pd.Timedelta("14D")


def _chunk(args):
    sym, deg, a, b = args
    fr = frames_for(sym)
    df = fr[KEYS[deg]]
    cv = counter_for(df, BASE)
    return a, [cv.top_counts(t, N=N, K=K3)[0] for t in range(a, b)]


def _small(args):
    sym, deg = args
    fr = frames_for(sym)
    st = degree_start(fr, deg, trade_start(sym, fr), pd.Timedelta("10D"))
    snapshots_deg(fr[KEYS[deg]], BASE, N, f"{sym}_{deg}", st)
    return sym, deg


def _v2(args):
    sym, kind = args
    from wave.v2 import snapshots_v2
    fr = frames_for(sym)
    snapshots_v2(fr["h4" if kind == "4h" else "d1"], BASE, N, f"{kind}_{sym}")
    return sym, kind


def main():
    syms = [a for a in sys.argv[1:] if not a.startswith("--")]
    with ProcessPoolExecutor(9) as ex:
        jobs = [(s, g) for s in syms for g in ("1w", "1d", "4h")]
        if "--v2" in sys.argv:
            list(ex.map(_v2, [(s, k) for s in syms for k in ("4h", "1d")]))
            print("v2 snapshots done", flush=True)
        for r in ex.map(_small, jobs):
            print("done", r, flush=True)
        for s in syms:
            fr = frames_for(s)
            df = fr["h1"]
            st = degree_start(fr, "1h", trade_start(s, fr), pd.Timedelta("10D"))
            path = V3DATA / (f"counts3_{s}_1h_b{BASE}_N{N}_K{K3}_s{st}_{len(df)}_"
                             f"{df.index[0]:%Y%m%d}_{df.index[-1]:%Y%m%d%H}.pkl")
            if path.exists():
                print("cached", s, flush=True)
                continue
            n = len(df)
            edges = [st + (n - st) * i // (CHUNKS * 3) for i in range(CHUNKS * 3 + 1)]
            out = [None] * n
            for a, part in ex.map(_chunk, [(s, "1h", edges[i], edges[i + 1]) for i in range(len(edges) - 1)]):
                out[a:a + len(part)] = part
            with open(path, "wb") as f:
                pickle.dump(out, f)
            print("1h done", s, flush=True)


if __name__ == "__main__":
    main()
