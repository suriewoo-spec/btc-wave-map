"""POST-HOLDOUT extras (dynamic invalidation exit, volume profile) on engine v2.
TRAIN-only selection + ablation; evaluation on TRAIN and the CONTAMINATED 2023+ period.
The 2014-2019 holdout is NOT touched (it was already used once for v2/v1).

Pre-declared selection (TRAIN, COMBINED S1-S4 PF, >= 30 trades):
  1. each component alone: exit in {rule, topk}; tp / stop with vp_days in {7, 30};
     filt with vp_days in {7, 30} x filt_x in {1, 2}
  2. keep the best option of every component that beats the baseline PF; evaluate that set
     together (vp_days of the best VP component); final = better of {set, best single}.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import wave.backtest as B  # noqa: E402
from wave.counter_v2 import counter_for  # noqa: E402
from wave.extras import FullLists, run_ext  # noqa: E402
from wave.pipeline import REPORT, TRAIN_END, TRAIN_START, bar_range, context  # noqa: E402
from wave.v2 import get_snaps_v2  # noqa: E402

GATE = dict(trades=50, pf=1.3, maxdd=0.25, pct=95)


def verdict(mt):
    ok = (mt["trades"] >= 50 and mt["exp_pct"] > 0 and mt["pf"] >= 1.3 and mt["maxdd"] <= 0.25
          and (mt.get("rand_pct") or 0) >= 95)
    return "PASS" if ok else "FAIL"


def main():
    P = json.loads((REPORT / "v2_frozen_params.json").read_text())
    h1, h4, d1, fund, asof, m = context()
    vol = h1["volume"].values.astype(float)
    s4, dtr, _ = get_snaps_v2(h4, d1, P["base"], P["N"])
    full = FullLists(counter_for(h4, P["base"]), P["N"])
    cfg = dict(max_stop=P["max_stop"], X=P["X"], corr_kinds=tuple(P["corr_kinds"]))
    a, b = bar_range(h1, TRAIN_START, TRAIN_END)

    def comb(ext, j0=a, j1=b):
        tr = [t for t in run_ext(m, vol, s4, dtr, j0, j1, cfg, "combined", ext, full)["ALL"] if t["entry_bar"] < j1]
        return B.metrics(m, tr, j0, j1), tr

    base, _ = comb({})
    cands = {"exit": [dict(exit="rule"), dict(exit="topk")],
             "tp": [dict(tp=True, vp_days=7), dict(tp=True, vp_days=30)],
             "stop": [dict(stop=True, vp_days=7), dict(stop=True, vp_days=30)],
             "filt": [dict(filt=True, vp_days=d, filt_x=x) for d in (7, 30) for x in (1.0, 2.0)]}
    abl = [dict(name="baseline v2", ext={}, m=base)]
    best = {}
    for comp, opts in cands.items():
        for ext in opts:
            mt, _ = comb(ext)
            abl.append(dict(name=comp, ext=ext, m=mt))
            print(comp, ext, mt["trades"], round(mt["pf"], 3), round(mt["exp_pct"] * 100, 2), round(mt["maxdd"], 2), flush=True)
            if mt["trades"] >= 30 and mt["pf"] > base["pf"] and (comp not in best or mt["pf"] > best[comp][1]["pf"]):
                best[comp] = (ext, mt)
    chosen = {}
    if best:
        vp_best = max((v for k, v in best.items() if k != "exit"), key=lambda v: v[1]["pf"], default=None)
        for k, (ext, _) in best.items():
            chosen.update(ext)
        if vp_best:
            chosen["vp_days"] = vp_best[0]["vp_days"]
        mt_set, _ = comb(chosen)
        abl.append(dict(name="chosen set", ext=dict(chosen), m=mt_set))
        single = max(best.values(), key=lambda v: v[1]["pf"])
        if single[1]["pf"] > mt_set["pf"] or mt_set["trades"] < 30:
            chosen = dict(single[0])
    print("CHOSEN", chosen, flush=True)

    # full evaluation (all books, random control, leverage) on TRAIN and contaminated 2023+
    out = {"chosen": chosen, "baseline_train_combined": base, "ablation_train": abl}
    periods = {"TRAIN": (a, b), "CONTAMINATED_2023plus": bar_range(h1, TRAIN_END, h1.index[-1] + pd.Timedelta("1h"))}
    for label, (j0, j1) in periods.items():
        for tag, ext in (("v2", {}), ("v2+extras", chosen)):
            books = dict(run_ext(m, vol, s4, dtr, j0, j1, cfg, "single", ext, full))
            books["COMBINED"] = run_ext(m, vol, s4, dtr, j0, j1, cfg, "combined", ext, full)["ALL"]
            books["S5"] = run_ext(m, vol, s4, dtr, j0, j1, cfg, "consensus", ext, full)["ALL"]
            res = {}
            for k, tr in books.items():
                tr = [t for t in tr if j0 <= t["entry_bar"] < j1]
                mt = B.metrics(m, tr, j0, j1)
                dist, pct = B.random_control(m, tr, j0, j1, runs=300)
                mt["rand_pct"] = pct
                mt["lev"] = B.leverage_sim(tr, (j1 - j0) / (24 * 365.25))
                mt["forced_exits"] = int(sum(t.get("forced", False) for t in tr))
                mt["verdict"] = verdict(mt)
                res[k] = mt
            out.setdefault(label, {})[tag] = res
            print(label, tag, {k: (v["trades"], round(v["pf"], 2), v["verdict"]) for k, v in res.items()}, flush=True)
    out["note"] = ("POST-HOLDOUT: extras selected on TRAIN only; 2023+ is contaminated (already seen); "
                   "the 2014-2019 holdout was NOT re-run. No clean holdout remains.")
    (REPORT / "v2x_extras_results.json").write_text(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    main()
