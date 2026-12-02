"""Engine v2: TRAIN-only parameter selection (2019-09-01 .. 2022-12-31, Binance futures 1h/4h).

Pre-declared objective (identical to v1, fixed before running):
  1. (base, N, max_stop): maximise COMBINED S1-S4 profit factor on TRAIN among combos with
     >= 60 trades (fallback >= 30); tie-break expectancy.
  2. X (S5 consensus): maximise S5 PF on TRAIN with >= 25 trades.
Writes report/v2_frozen_params.json (with a parameter hash) BEFORE any holdout bar is touched.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402

from wave.backtest import metrics, run  # noqa: E402
from wave.pipeline import (GRID_BASE, GRID_MAXSTOP, GRID_N, GRID_X, REPORT, TRAIN_END, TRAIN_START,  # noqa: E402
                           bar_range, context)
from wave.v2 import V2_CFG_EXTRA, get_snaps_v2, param_hash  # noqa: E402


def main():
    out = REPORT / "v2_frozen_params.json"
    if out.exists() and "--force" not in sys.argv:
        print("v2 params already frozen:", out.read_text())
        return
    h1, h4, d1, fund, asof, m = context()
    j0, j1 = bar_range(h1, TRAIN_START, TRAIN_END)
    rows = []
    for base in GRID_BASE:
        for N in GRID_N:
            s4, dtr, _ = get_snaps_v2(h4, d1, base, N)
            for ms in GRID_MAXSTOP:
                cfg = dict(max_stop=ms, **V2_CFG_EXTRA)
                tr = [t for t in run(m, s4, dtr, j0, j1, cfg, mode="combined")["ALL"] if t["entry_bar"] < j1]
                mt = metrics(m, tr, j0, j1)
                single = run(m, s4, dtr, j0, j1, cfg, mode="single")
                per = {k: metrics(m, [t for t in v if t["entry_bar"] < j1], j0, j1) for k, v in single.items()}
                rows.append(dict(base=base, N=N, max_stop=ms, combined=mt, per_setup=per))
                print(base, N, ms, mt["trades"], round(mt["pf"], 3), round(mt["exp_pct"] * 100, 3), flush=True)
    elig = [r for r in rows if r["combined"]["trades"] >= 60] or [r for r in rows if r["combined"]["trades"] >= 30]
    best = max(elig, key=lambda r: (r["combined"]["pf"], r["combined"]["exp_pct"]))
    s4, dtr, _ = get_snaps_v2(h4, d1, best["base"], best["N"])
    xrows = []
    for X in GRID_X:
        cfg = dict(max_stop=best["max_stop"], X=X, **V2_CFG_EXTRA)
        tr = [t for t in run(m, s4, dtr, j0, j1, cfg, mode="consensus")["ALL"] if t["entry_bar"] < j1]
        mt = metrics(m, tr, j0, j1)
        xrows.append(dict(X=X, s5=mt))
        print("X", X, mt["trades"], round(mt["pf"], 3), flush=True)
    xe = [r for r in xrows if r["s5"]["trades"] >= 25] or xrows
    bx = max(xe, key=lambda r: (np.nan_to_num(r["s5"]["pf"]), r["s5"]["exp_pct"]))
    frozen = dict(engine="v2", base=best["base"], N=best["N"], max_stop=best["max_stop"], X=bx["X"], K=5,
                  corr_kinds=list(V2_CFG_EXTRA["corr_kinds"]),
                  selected_on="TRAIN 2019-09-01..2022-12-31 only (Binance USDT-M 1h/4h + Bitstamp daily)",
                  data_asof=str(asof), frozen_utc=datetime.now(timezone.utc).isoformat())
    frozen["hash"] = param_hash(frozen)
    out.write_text(json.dumps(frozen, indent=2))
    (REPORT / "v2_tuning_train.json").write_text(json.dumps(dict(grid=rows, x_grid=xrows), indent=1, default=float))
    print("FROZEN", frozen)


if __name__ == "__main__":
    main()
