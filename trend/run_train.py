"""Step 1: run V01-V10 on TRAIN, select by pre-declared metric, build V11, freeze selection.json."""
import json, os, hashlib, datetime
import numpy as np
import pandas as pd
from . import strategies as S, backtest as B, data as D

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
os.makedirs(OUT, exist_ok=True)
VT = dict(target_vol=0.40, cap=2.0, days=30)


def score(m):
    return m["cagr"] / m["max_dd"] if m["max_dd"] > 0 else -np.inf


def main():
    sel_path = os.path.join(HERE, "selection.json")
    if os.path.exists(sel_path):
        raise SystemExit("selection.json already frozen; refusing to re-select.")
    vs = S.load_list()
    d = D.load("TRAIN")
    rows = {}
    for v in vs[:10]:
        r = B.simulate(v, d, "TRAIN")
        rows[v["id"]] = B.metrics(r)
    elig = {k: m for k, m in rows.items() if m["trades"] >= 30}
    pool = elig if elig else rows
    base = max(pool, key=lambda k: score(pool[k]))
    bv = next(v for v in vs if v["id"] == base)
    r11 = B.simulate(bv, d, "TRAIN", vt=VT)
    rows["V11_voltarget_on_best"] = B.metrics(r11)
    m11 = rows["V11_voltarget_on_best"]
    final = "V11_voltarget_on_best" if (m11["trades"] >= 30 and score(m11) > score(rows[base])) else base
    for k, m in rows.items():
        m["score_cagr_over_dd"] = score(m)
    pd.DataFrame(rows).T.to_csv(os.path.join(OUT, "train_metrics.csv"))
    h = hashlib.sha256(open(os.path.join(HERE, "strategy_list.json"), "rb").read()).hexdigest()
    sel = dict(frozen_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), strategy_list_sha256=h,
               base_best=base, final_selected=final, vt_params=VT, low_n_fallback=not bool(elig),
               train_scores={k: round(float(m["score_cagr_over_dd"]), 4) for k, m in rows.items()})
    json.dump(sel, open(sel_path, "w"), indent=1)
    print(json.dumps(sel, indent=1))
    print(pd.DataFrame(rows).T[["trades", "cagr", "max_dd", "pf", "sharpe", "score_cagr_over_dd"]].round(3))


if __name__ == "__main__":
    main()
