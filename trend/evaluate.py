"""Step 2: evaluate a period with the frozen selection.

  python -m trend.evaluate HOLDOUT   (runs once; logs trend/holdout_run_log.json; refuses re-run)
  python -m trend.evaluate TRAIN
  python -m trend.evaluate CONTAM    (2023-01..asof, already-seen period)

Everything needed for the report is saved in trend/results/<PERIOD>_*.
"""
import json, os, sys, datetime, pickle
import numpy as np
import pandas as pd
from scipy import stats
from . import strategies as S, backtest as B, data as D

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
os.makedirs(OUT, exist_ok=True)


def variants_with_v11(sel):
    vs = S.load_list()
    base = next(v for v in vs if v["id"] == sel["base_best"])
    out = []
    for v in vs:
        if v["family"] == "vol_target":
            out.append((v["id"], base, sel["vt_params"]))
        else:
            out.append((v["id"], v, None))
    return out


def run(period, force=False):
    sel = json.load(open(os.path.join(HERE, "selection.json")))
    log_path = os.path.join(HERE, "holdout_run_log.json")
    if period == "HOLDOUT":
        if os.path.exists(log_path) and not force:
            raise SystemExit("HOLDOUT already run once (see holdout_run_log.json). Use --force only if you accept "
                             "labelling the new run CONTAMINATED.")
    d = D.load(period)
    costs = {"base_0.07pct": B.BASE_COST}
    if period == "HOLDOUT":
        costs["stress_0.15pct"] = 0.0005 + 0.0010
    final_id = sel["final_selected"]
    res_all, metr, rc, daily_rets, eqs = {}, {}, {}, {}, {}
    for cname, c in costs.items():
        for vid, v, vt in variants_with_v11(sel):
            r = B.simulate(v, d, period, cost=c, vt=vt)
            m = B.metrics(r)
            metr[(cname, vid)] = m
            if cname == "base_0.07pct":
                res_all[vid] = r
                rc[vid] = B.random_control(r, cost=c, n_runs=1000, seed=42) if len(r["trades"]) else None
                dd = B.daily(r["equity"])
                daily_rets[vid] = np.log(dd.clip(lower=1e-12)).diff().dropna()
                eqs[vid] = r["equity"]
    bh = B.buy_hold(d, period)
    mbh = B.metrics(bh)
    R = pd.DataFrame(daily_rets).dropna()
    wrc = B.white_rc(R.values)
    # DSR for the selected variant, N=11 trials, per-day SR
    srs = (R.mean() / R.std()).values
    rsel = R[final_id]
    dsr = B.deflated_sharpe(rsel.mean() / rsel.std(), srs, len(rsel), stats.skew(rsel), stats.kurtosis(rsel, fisher=False))
    dsr["psr_single"] = B.psr(rsel.values)
    # leverage sims (selected)
    vid, v, vt = next(x for x in variants_with_v11(sel) if x[0] == final_id)
    lev = {}
    for L in (1, 2, 3, 5):
        r = B.simulate(v, d, period, lev=L, vt=vt)
        m = B.metrics(r)
        lev[L] = dict(cagr=m["cagr"], max_dd=m["max_dd"], final=float(r["equity"].iloc[-1]), liquidated=r["liquidated"],
                      liq_time=(str(r["trades"]["exit_t"].iloc[-1]) if r["liquidated"] else None))
        eqs[f"{final_id}_lev{L}"] = r["equity"]
    ruin = B.ruin_bootstrap(res_all[final_id]["trades"])
    # Bonferroni across 11 on random-control p
    alpha = 0.05 / 11
    bonf = {k: dict(p=x["p_value"], pass_bonf=bool(x["p_value"] < alpha)) for k, x in rc.items() if x}
    # gate for selected
    ms = metr[("base_0.07pct", final_id)]
    gate = dict(
        trades=dict(value=ms["trades"], need=50, ok=bool(ms["trades"] >= 50)),
        expectancy=dict(value=ms["expectancy"], need=">0", ok=bool(ms["expectancy"] > 0)),
        pf=dict(value=ms["pf"], need=1.3, ok=bool(ms["pf"] >= 1.3)),
        max_dd_1x=dict(value=ms["max_dd"], need=0.25, ok=bool(ms["max_dd"] <= 0.25)),
        random_pctile=dict(value=rc[final_id]["pctile"], need=95, ok=bool(rc[final_id]["pctile"] >= 95)),
    )
    gate["PASS"] = all(g["ok"] for g in gate.values())
    out = dict(period=period, run_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
               selection=sel, final_selected=final_id,
               metrics={f"{c}|{v}": m for (c, v), m in metr.items()}, buy_hold=mbh, random_control=rc,
               white_rc=wrc, white_rc_variants=list(R.columns), dsr=dsr, bonferroni_alpha=alpha, bonferroni=bonf,
               leverage=lev, ruin_bootstrap=ruin, gate=gate)
    pickle.dump(dict(out=out, eqs=eqs, bh=bh, trades={k: r["trades"] for k, r in res_all.items()}),
                open(os.path.join(OUT, f"{period}.pkl"), "wb"))
    js = json.loads(json.dumps(out, default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else
                               (bool(o) if isinstance(o, np.bool_) else str(o))))
    json.dump(js, open(os.path.join(OUT, f"{period}.json"), "w"), indent=1)
    if period == "HOLDOUT":
        prev = json.load(open(log_path)) if os.path.exists(log_path) else {"runs": []}
        prev["runs"].append(dict(run_utc=out["run_utc"], contaminated=bool(force and prev["runs"]),
                                 strategy_list_sha256=sel["strategy_list_sha256"], final_selected=final_id,
                                 variants_run=[x[0] for x in variants_with_v11(sel)], costs=list(costs),
                                 gate=js["gate"]))
        json.dump(prev, open(log_path, "w"), indent=1)
    tbl = pd.DataFrame({v: metr[("base_0.07pct", v)] for v in R.columns}).T
    tbl["rand_pct"] = [rc[v]["pctile"] if rc[v] else np.nan for v in tbl.index]
    print(period, "final:", final_id)
    print(tbl[["trades", "cagr", "max_dd", "pf", "expectancy", "sharpe", "rand_pct"]].round(3))
    print("B&H", {k: round(float(mbh[k]), 3) for k in ["cagr", "max_dd", "sharpe"]})
    print("gate", json.dumps(js["gate"], indent=0))
    print("whiteRC", wrc, "DSR", dsr)
    print("lev", lev)
    print("ruin", ruin)
    return out


if __name__ == "__main__":
    run(sys.argv[1], force="--force" in sys.argv)
