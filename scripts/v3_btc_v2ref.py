"""Reference: engine v2 (frozen, 4h-only) on the same BTC OOS years 2017..2026 as the v3
walk-forward (v2 params come from 2019-22, so that part is in-sample for v2)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import wave.backtest as B  # noqa: E402
from wave.precompute import daily_trend  # noqa: E402
from wave.v2 import snapshots_v2  # noqa: E402
from wave.v3.data import btc_long_frames  # noqa: E402

REPORT = Path(__file__).resolve().parent.parent / "report"


def main():
    P2 = json.loads((REPORT / "v2_frozen_params.json").read_text())
    fr = btc_long_frames()
    m = B.build_market(fr["h1"], fr["h4"], fr["d1"], fr["fund"])
    s4 = snapshots_v2(fr["h4"], 2.0, 13, "4h_BTClong")
    dtr = daily_trend(snapshots_v2(fr["d1"], 2.0, 13, "1d_BTClong"))
    cfg = dict(max_stop=P2["max_stop"], X=P2["X"], corr_kinds=tuple(P2["corr_kinds"]))
    idx = fr["h1"].index
    a0, b0 = int(np.searchsorted(idx, pd.Timestamp("2017-01-01", tz="UTC"))), len(idx) - 1
    out = {}
    books = dict(COMBINED=B.run(m, s4, dtr, a0, b0, cfg, mode="combined")["ALL"],
                 S5=B.run(m, s4, dtr, a0, b0, cfg, mode="consensus")["ALL"],
                 S4=B.run(m, s4, dtr, a0, b0, cfg, mode="single")["S4"])
    for k, tr in books.items():
        mt = B.metrics(m, tr, a0, b0)
        _, pct = B.random_control(m, tr, a0, b0, runs=500)
        yrs = {}
        for y in range(2017, 2027):
            t = [x for x in tr if idx[x["entry_bar"]].year == y]
            p = np.array([x["pnl"] for x in t])
            yrs[y] = dict(trades=len(t), sum=float(p.sum()) if len(p) else 0.0,
                          pf=float(p[p > 0].sum() / -p[p <= 0].sum()) if len(p) and (p <= 0).any() else None)
        out[k] = dict(metrics=mt, rand_pct=pct, years=yrs)
    (REPORT / "v3_btc_v2_reference.json").write_text(json.dumps(out, indent=1, default=float))
    for k, v in out.items():
        print(k, {x: round(v["metrics"][x], 3) for x in ("trades", "pf", "exp_pct", "maxdd", "cagr")}, v["rand_pct"])


if __name__ == "__main__":
    main()
