"""PRIMARY v3 validation: BTC anchored walk-forward 2017..2026 (재검증, 이미 본 데이터 재사용).

Per report/v3_protocol.json amendment 1. Tune on 2014-01-01..Y+1, test year Y+1, stitch.
Writes report/v3_walkforward.json (+ trades csv, equity png). Logs the run first.
"""
import itertools
import json
import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import wave.backtest as B  # noqa: E402
from wave.v3 import bt3  # noqa: E402
from wave.v3.data import V3DATA, btc_long_frames  # noqa: E402
from wave.v3.degrees import all_snapshots  # noqa: E402
from wave.v3.dsr import dsr  # noqa: E402
from wave.v3.pooled import pct_rank, random_matrix  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report"
START = pd.Timestamp("2014-01-01", tz="UTC")
BASE_SIDE, SLIP_SIDE = 0.0005 + 0.0002, 0.0005 + 0.0010
N_TRIALS = 500


def ctx_and_events():
    fr = btc_long_frames()
    sn = all_snapshots(fr, 2.0, 13, START, "BTCUSDT")
    ctx = bt3.Ctx(fr, sn)
    h1 = fr["h1"]
    j0 = int(np.searchsorted(h1.index, START))
    j1 = len(h1) - 1
    p = V3DATA / f"events_BTClong_{j0}_{j1}_{len(h1)}.pkl"
    if p.exists():
        ev = pickle.loads(p.read_bytes())
    else:
        ev = bt3.build_events(ctx, j0, j1)
        p.write_bytes(pickle.dumps(ev))
    return fr, ctx, ev, j0, j1


def grid(proto):
    G = proto["grid"]
    return [dict(rule=r, max_stop=m, trig=t, be=b, vp=v)
            for r, m, t, b, v in itertools.product(G["rule"], G["max_stop"], G["trig"], G["be"], G["vp"])]


def pick(rows, years):
    for mn in (10 * years, 5 * years):
        ok = [r for r in rows if r["trades"] >= mn]
        if ok:
            return max(ok, key=lambda r: (r["pf"], r["exp"])), mn
    return max(rows, key=lambda r: (r["trades"], r["pf"])), 0


def summ(m, tr, a, b):
    mt = B.metrics(m, tr, a, b)
    return dict(trades=mt["trades"], pf=mt["pf"], exp=mt["exp_pct"], maxdd=mt["maxdd"], win=mt["win_rate"],
                total=mt["total"], cagr=mt["cagr"])


def main():
    proto = json.loads((REPORT / "v3_protocol.json").read_text())
    log = REPORT / "v3_walkforward_run_log.json"
    prev = json.loads(log.read_text()) if log.exists() else {"runs": []}
    contaminated = bool(prev["runs"])
    if contaminated and "--force" not in sys.argv:
        print("walk-forward already run; --force labels it a re-run"); return
    prev["runs"].append(dict(utc=datetime.now(timezone.utc).isoformat(), protocol_hash=proto["sha256_16"],
                             rerun=contaminated, label="재검증(이미 본 데이터 재사용)"))
    log.write_text(json.dumps(prev, indent=1))

    fr, ctx, ev, J0, J1 = ctx_and_events()
    m, idx = ctx.m, fr["h1"].index
    print("events", len(ev), flush=True)
    configs = grid(proto)
    jy = lambda y: int(np.searchsorted(idx, pd.Timestamp(f"{y}-01-01", tz="UTC")))
    out = {"label": "재검증(이미 본 데이터 재사용)", "protocol_hash": proto["sha256_16"], "rerun": contaminated,
           "folds": []}
    for side_name, side in (("base", BASE_SIDE), ("slip0.1", SLIP_SIDE)):
        B.SIDE = side
        stitched, busy, folds = [], -1, []
        for Y1 in range(2017, 2027):
            a, b = jy(Y1), (jy(Y1 + 1) if Y1 < 2026 else J1)
            yrs = (a - J0) / (24 * 365.25)
            rows = []
            for P in configs:
                tr = bt3.run3(ctx, ev, J0, a, P)
                s = summ(m, tr, J0, a)
                rows.append(dict(P, trades=s["trades"], pf=s["pf"], exp=s["exp"]))
            best, mn = pick(rows, round(yrs))
            P = {k: best[k] for k in ("rule", "max_stop", "trig", "be", "vp")}
            tr = bt3.run3(ctx, ev, a, b, P, busy0=busy)
            if tr:
                busy = tr[-1]["exit_bar"] + 1
            for t in tr:
                t["year"] = Y1
            stitched += tr
            folds.append(dict(year=Y1, params=P, tune_trades=best["trades"], tune_pf=best["pf"], min_trades=mn,
                              oos=summ(m, tr, a, b)))
            print(side_name, Y1, P, folds[-1]["oos"]["trades"], round(folds[-1]["oos"]["pf"], 2)
                  if folds[-1]["oos"]["trades"] else "-", flush=True)
        a0, b0 = jy(2017), J1
        st = summ(m, stitched, a0, b0)
        res = dict(folds=folds, stitched=st)
        if side_name == "base":
            # random-entry control: each trade re-entered inside its own test year
            runs = 500
            mats = []
            for Y1 in range(2017, 2027):
                tY = [t for t in stitched if t["year"] == Y1]
                if tY:
                    a, b = jy(Y1), (jy(Y1 + 1) if Y1 < 2026 else J1)
                    mats.append(random_matrix(m, tY, a, b, runs=runs, seed=100 + Y1))
            M = np.concatenate(mats, axis=1)
            dist = np.nanmean(M, axis=1)
            actual = float(np.mean([t["pnl"] for t in stitched]))
            res["random"] = dict(runs=runs, pct=pct_rank(dist, actual), mean=float(np.mean(dist)),
                                 p95=float(np.percentile(dist, 95)))
            # DSR: variance of per-trade Sharpe across the 24 configs, full 2014..2026 (proxy)
            srs = []
            for P in configs:
                tr = bt3.run3(ctx, ev, J0, J1, P)
                r = np.array([t["pnl"] for t in tr])
                if len(r) > 2 and r.std(ddof=1) > 0:
                    srs.append(r.mean() / r.std(ddof=1))
            res["trial_sr"] = srs
            res["dsr"] = dsr([t["pnl"] for t in stitched], float(np.var(srs, ddof=1)), N_TRIALS)
            g = res
            gate = dict(trades=st["trades"] >= 100, exp=st["exp"] > 0, pf=st["pf"] >= 1.3, maxdd=st["maxdd"] <= 0.25,
                        random=res["random"]["pct"] >= 95, dsr=(res["dsr"]["dsr"] or 0) >= 0.95)
            res["gate"] = gate
            res["verdict"] = "PASS" if all(gate.values()) else "FAIL"
            res["positive_years"] = sum(1 for f in folds if f["oos"]["trades"] and f["oos"]["total"] > 0)
            # references over the same OOS span
            eqm = B.ema_cross(m, fr["h4"], a0, b0)
            res["ref_ema"] = summ(m, eqm, a0, b0)
            res["ref_bh"] = dict(total=float(m.c[b0 - 1] / m.o[a0] - 1),
                                 maxdd=float((1 - m.c[a0:b0] / np.maximum.accumulate(m.c[a0:b0])).max()))
            rows = [dict(year=t["year"], entry_time=str(idx[t["entry_bar"]]), exit_time=str(idx[min(t["exit_bar"], len(idx) - 1)]),
                         dir=t["dir"], ttype=t["ttype"], entry=t["entry"], stop=t["stop"], tp1=t["tp1"], tp2=t["tp2"],
                         pnl_pct=t["pnl"] * 100, R=t["R"], tp_src=t["tp_src"], votes=json.dumps(t["votes"]),
                         pats=json.dumps(t["pats"])) for t in stitched]
            pd.DataFrame(rows).to_csv(REPORT / "v3_trades_btc_walkforward.csv", index=False)
            eq, _ = B.equity_curve(m, stitched, a0, b0)
            fig, ax = plt.subplots(figsize=(11, 5))
            ax.plot(idx[a0:b0], eq, label=f"v3 stitched OOS ({len(stitched)} trades)")
            emq, _ = B.equity_curve(m, eqm, a0, b0)
            ax.plot(idx[a0:b0], emq, ls="--", lw=1, label="4h EMA20/50")
            ax.plot(idx[a0:b0], m.c[a0:b0] / m.o[a0], color="grey", lw=0.8, label="BTC buy&hold")
            ax.set_yscale("log"); ax.grid(alpha=.3); ax.legend()
            ax.set_title("BTC walk-forward OOS 2017-2026 (re-validation on already-seen data), 1x after costs")
            fig.tight_layout(); fig.savefig(REPORT / "v3_equity_btc_walkforward.png", dpi=110); plt.close(fig)
        out[side_name] = res
    B.SIDE = BASE_SIDE
    (REPORT / "v3_walkforward.json").write_text(json.dumps(out, indent=1, default=float))
    print(json.dumps({k: out["base"][k] for k in ("stitched", "random", "dsr", "gate", "verdict", "positive_years")},
                     default=float, indent=1))


if __name__ == "__main__":
    main()
