"""Yearly walk-forward (expanding window). For each year Y in 2021..2026 the same
pre-declared objective as tune.py picks (base, N, max_stop) and X using only data before Y,
then the year Y is scored out-of-sample. Runs are done once over the full history and
trades are sliced by entry year (counts at t use only data <= t, so this equals separate
runs apart from positions straddling a year boundary).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from wave.backtest import metrics, run  # noqa: E402
from wave.pipeline import (GRID_BASE, GRID_MAXSTOP, GRID_N, GRID_X, REPORT, TRAIN_START, bar_range,  # noqa: E402
                           context, get_snaps)

YEARS = list(range(2021, 2027))


def main():
    h1, h4, d1, fund, asof, m = context()
    J0, J1 = bar_range(h1, TRAIN_START, h1.index[-1] + pd.Timedelta("1h"))
    books = {}
    for base in GRID_BASE:
        for N in GRID_N:
            s4, dtr, _ = get_snaps(h4, d1, base, N)
            for ms in GRID_MAXSTOP:
                books[(base, N, ms, "C")] = run(m, s4, dtr, J0, J1, dict(max_stop=ms), mode="combined")["ALL"]
                sg = run(m, s4, dtr, J0, J1, dict(max_stop=ms), mode="single")
                for k, v in sg.items():
                    books[(base, N, ms, k)] = v
                for X in GRID_X:
                    books[(base, N, ms, f"S5X{X}")] = run(m, s4, dtr, J0, J1, dict(max_stop=ms, X=X),
                                                          mode="consensus")["ALL"]
            print("ran", base, N, flush=True)

    def sl(tr, a, b):
        return [t for t in tr if a <= t["entry_bar"] < b]

    rows = []
    for Y in YEARS:
        a, b = bar_range(h1, TRAIN_START, pd.Timestamp(f"{Y}-01-01", tz="UTC"))
        ya, yb = bar_range(h1, pd.Timestamp(f"{Y}-01-01", tz="UTC"), pd.Timestamp(f"{Y + 1}-01-01", tz="UTC"))
        if ya >= yb:
            continue
        cand = []
        for base in GRID_BASE:
            for N in GRID_N:
                for ms in GRID_MAXSTOP:
                    mt = metrics(m, sl(books[(base, N, ms, "C")], a, b), a, b)
                    cand.append(((base, N, ms), mt))
        need = 60 * (b - a) / (24 * 365.25 * 3.33)  # scale the 60-trade floor to window length
        elig = [c for c in cand if c[1]["trades"] >= need] or cand
        (base, N, ms), _ = max(elig, key=lambda c: (np.nan_to_num(c[1]["pf"]), c[1]["exp_pct"]))
        xs = [(X, metrics(m, sl(books[(base, N, ms, f"S5X{X}")], a, b), a, b)) for X in GRID_X]
        xe = [x for x in xs if x[1]["trades"] >= need * 25 / 60] or xs
        X = max(xe, key=lambda x: (np.nan_to_num(x[1]["pf"]), x[1]["exp_pct"]))[0]
        row = dict(year=Y, base=base, N=N, max_stop=ms, X=X)
        for name in ("S1", "S2", "S3", "S4", "C", f"S5X{X}"):
            mt = metrics(m, sl(books[(base, N, ms, name)], ya, yb), ya, yb)
            key = "S5" if name.startswith("S5") else ("COMBINED" if name == "C" else name)
            row[key] = dict(trades=mt["trades"], exp_pct=mt["exp_pct"], pf=mt["pf"], total=mt["total"],
                            maxdd=mt["maxdd"])
        rows.append(row)
        print(Y, (base, N, ms, X), row["COMBINED"]["trades"], round(row["COMBINED"]["total"], 3),
              round(row["S5"]["total"], 3), flush=True)
    (REPORT / "walkforward.json").write_text(json.dumps(rows, indent=1, default=float))


if __name__ == "__main__":
    main()
