"""Engine v2 (frozen) on TRAIN, the contaminated 2023+ period, and the untouched HOLDOUT
(Bitstamp BTC/USD spot 2014-01-01 .. 2019-08-31). v1 (frozen) is also run on HOLDOUT.

The HOLDOUT is evaluated exactly once: report/v2_holdout_run_log.json gets an entry
(UTC timestamp + parameter hashes) BEFORE any holdout bar is simulated. A second run needs
--force and every result is then labelled CONTAMINATED.
"""
import json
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
from wave.data_bitstamp import HOLDOUT_END, HOLDOUT_START  # noqa: E402
from wave.pipeline import REPORT, TRAIN_END, TRAIN_START, bar_range, context  # noqa: E402
from wave.precompute import daily_trend, snapshots  # noqa: E402
from wave.v2 import V2_CFG_EXTRA, get_snaps_v2, holdout_context, param_hash, snapshots_v2  # noqa: E402

GATE = dict(trades=50, pf=1.3, maxdd=0.25, pct=95)
BASE_SIDE = 0.0005 + 0.0002
SLIP_SIDE = 0.0005 + 0.0010
LOG = REPORT / "v2_holdout_run_log.json"


def verdict(mt):
    ok = (mt["trades"] >= GATE["trades"] and mt["exp_pct"] > 0 and mt["pf"] >= GATE["pf"]
          and mt["maxdd"] <= GATE["maxdd"] and (mt.get("rand_pct") or 0) >= GATE["pct"])
    return "PASS" if ok else "FAIL"


def evaluate(m, h4, s4, dtr, j0, j1, cfg, side, runs=300, ema=True):
    B.SIDE = side
    books = dict(B.run(m, s4, dtr, j0, j1, cfg, mode="single"))
    books["COMBINED"] = B.run(m, s4, dtr, j0, j1, cfg, mode="combined")["ALL"]
    books["S5"] = B.run(m, s4, dtr, j0, j1, cfg, mode="consensus")["ALL"]
    if ema:
        books["EMA20/50"] = B.ema_cross(m, h4, j0, j1)
    years = (j1 - j0) / (24 * 365.25)
    out = {}
    for name, tr in books.items():
        tr = [t for t in tr if j0 <= t["entry_bar"] < j1]
        mt = B.metrics(m, tr, j0, j1)
        if name != "EMA20/50":
            dist, pct = B.random_control(m, tr, j0, j1, runs=runs)
            mt["rand_pct"] = pct
            mt["rand_mean"] = float(np.mean(dist)) if len(dist) else float("nan")
            mt["rand_p95"] = float(np.percentile(dist, 95)) if len(dist) else float("nan")
            mt["rand_runs"] = runs
        else:
            mt["rand_pct"] = float("nan")
        mt["lev"] = B.leverage_sim(tr, years)
        mt["verdict"] = verdict(mt) if name != "EMA20/50" else "ref"
        out[name] = dict(metrics=mt, trades=tr)
    B.SIDE = BASE_SIDE
    return out


def dump_trades(res, idx, path):
    rows = []
    for k, v in res.items():
        for t in v["trades"]:
            rows.append(dict(book=k, setup=t.get("setup", k), pattern=t.get("pattern", ""),
                             entry_time=idx[t["entry_bar"]], exit_time=idx[min(t["exit_bar"], len(idx) - 1)],
                             dir=t["dir"], entry=t["entry"], stop=t.get("stop"), tp1=t.get("tp1"), tp2=t.get("tp2"),
                             pnl_pct=t["pnl"] * 100, R=t["R"], mae_pct=t["mae"] * 100, consensus=t.get("consensus")))
    pd.DataFrame(rows).to_csv(path, index=False)


def plot(m, idx, res, j0, j1, title, path):
    fig, ax = plt.subplots(figsize=(11, 5.5))
    x = idx[j0:j1]
    for name, r in res.items():
        eq, _ = B.equity_curve(m, r["trades"], j0, j1)
        ax.plot(x, eq, lw=1.6 if name in ("COMBINED", "S5") else 1.0, ls="--" if name == "EMA20/50" else "-",
                label=f"{name} ({len(r['trades'])})")
    ax.plot(x, m.c[j0:j1] / m.c[j0], color="grey", lw=0.8, alpha=0.6, label="BTC buy&hold")
    ax.set_yscale("log"); ax.axhline(1, color="k", lw=0.5); ax.set_title(title); ax.legend(fontsize=8, ncol=3)
    ax.grid(alpha=0.3); fig.tight_layout(); fig.savefig(path, dpi=110); plt.close(fig)


def metrics_only(res):
    return {k: v["metrics"] for k, v in res.items()}


def main():
    P2 = json.loads((REPORT / "v2_frozen_params.json").read_text())
    P1 = json.loads((REPORT / "frozen_params.json").read_text())
    assert param_hash(P2) == P2["hash"], "v2 frozen params were edited after freezing"
    contaminated = False
    prev = json.loads(LOG.read_text()) if LOG.exists() else {"runs": []}
    if prev["runs"]:
        if "--force" not in sys.argv:
            print("HOLDOUT already run once (report/v2_holdout_run_log.json). --force marks results CONTAMINATED.")
            return
        contaminated = True
    prev["runs"].append(dict(utc=datetime.now(timezone.utc).isoformat(), v2_param_hash=P2["hash"], v2_params=P2,
                             v1_param_hash=param_hash(P1), v1_params=P1, contaminated=contaminated,
                             holdout=[str(HOLDOUT_START), str(HOLDOUT_END)],
                             note="first look at HOLDOUT for both v2 and v1" if not contaminated else "RE-RUN"))
    LOG.write_text(json.dumps(prev, indent=2))

    cfg2 = dict(max_stop=P2["max_stop"], X=P2["X"], corr_kinds=tuple(P2["corr_kinds"]))
    cfg1 = dict(max_stop=P1["max_stop"], X=P1["X"])
    R = {"contaminated_rerun": contaminated, "v2_params": P2, "v1_params": P1}

    # ---------------- HOLDOUT (Bitstamp spot, funding 0)
    hh1, hh4, hd1, _, hm = holdout_context()
    j0, j1 = bar_range(hh1, HOLDOUT_START, HOLDOUT_END)
    s4v2 = snapshots_v2(hh4, P2["base"], P2["N"], "4hBS")
    dtv2 = daily_trend(snapshots_v2(hd1, P2["base"], P2["N"], "1dBS"))
    s4v1 = snapshots(hh4, P1["base"], P1["N"], "4hBS")
    dtv1 = daily_trend(snapshots(hd1, P1["base"], P1["N"], "1dBS"))
    H = {}
    H["v2"] = evaluate(hm, hh4, s4v2, dtv2, j0, j1, cfg2, BASE_SIDE)
    H["v2_slip0.1"] = evaluate(hm, hh4, s4v2, dtv2, j0, j1, cfg2, SLIP_SIDE)
    H["v1"] = evaluate(hm, hh4, s4v1, dtv1, j0, j1, cfg1, BASE_SIDE)
    H["v1_slip0.1"] = evaluate(hm, hh4, s4v1, dtv1, j0, j1, cfg1, SLIP_SIDE)
    R["HOLDOUT"] = {k: metrics_only(v) for k, v in H.items()}
    R["HOLDOUT_period"] = [str(hh1.index[j0]), str(hh1.index[j1 - 1])]
    R["verdict_HOLDOUT_v2"] = {k: v["metrics"]["verdict"] for k, v in H["v2"].items() if k != "EMA20/50"}
    R["verdict_HOLDOUT_v1"] = {k: v["metrics"]["verdict"] for k, v in H["v1"].items() if k != "EMA20/50"}
    dump_trades(H["v2"], hh1.index, REPORT / "v2_trades_holdout.csv")
    dump_trades(H["v1"], hh1.index, REPORT / "v1_trades_holdout.csv")
    plot(hm, hh1.index, H["v2"], j0, j1, "HOLDOUT 2014-2019 Bitstamp spot, engine v2 (1x, after costs)",
         REPORT / "v2_equity_holdout.png")
    plot(hm, hh1.index, H["v1"], j0, j1, "HOLDOUT 2014-2019 Bitstamp spot, engine v1 (1x, after costs)",
         REPORT / "v1_equity_holdout.png")
    print("HOLDOUT v2", json.dumps(R["verdict_HOLDOUT_v2"]), flush=True)

    # ---------------- TRAIN and contaminated 2023+ (Binance futures, funding)
    h1, h4, d1, fund, asof, m = context()
    s4, dtr, _ = get_snaps_v2(h4, d1, P2["base"], P2["N"])
    for label, (a, b) in {"TRAIN": bar_range(h1, TRAIN_START, TRAIN_END),
                          "CONTAMINATED_2023plus": bar_range(h1, TRAIN_END, h1.index[-1] + pd.Timedelta("1h"))}.items():
        res = evaluate(m, h4, s4, dtr, a, b, cfg2, BASE_SIDE)
        R[label] = {"v2": metrics_only(res), "period": [str(h1.index[a]), str(h1.index[b - 1])]}
        dump_trades(res, h1.index, REPORT / f"v2_trades_{label.lower()}.csv")
        plot(m, h1.index, res, a, b, f"{label} engine v2 (1x, after costs & funding)",
             REPORT / f"v2_equity_{label.lower()}.png")
    (REPORT / "v2_results.json").write_text(json.dumps(R, indent=1, default=float))
    print("done")


if __name__ == "__main__":
    main()
