"""Run TRAIN and TEST with the FROZEN parameters (report/frozen_params.json).

TEST is meant to be run once. A log (report/test_run_log.json) is written on the first run;
re-running requires --force and marks every result as CONTAMINATED.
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

from wave.backtest import ema_cross, equity_curve, leverage_sim, metrics, random_control, run  # noqa: E402
from wave.pipeline import REPORT, TRAIN_END, TRAIN_START, bar_range, context, get_snaps  # noqa: E402

PASS = dict(trades=50, pf=1.3, maxdd=0.25, pct=95)


def evaluate_period(m, h1, h4, s4, dtr, j0, j1, P, label):
    cfg = dict(max_stop=P["max_stop"], X=P["X"])
    single = run(m, s4, dtr, j0, j1, cfg, mode="single")
    books = {k: v for k, v in single.items()}
    books["COMBINED"] = run(m, s4, dtr, j0, j1, cfg, mode="combined")["ALL"]
    books["S5"] = run(m, s4, dtr, j0, j1, cfg, mode="consensus")["ALL"]
    books["EMA20/50"] = ema_cross(m, h4, j0, j1)
    years = (j1 - j0) / (24 * 365.25)
    out = {}
    for name, tr in books.items():
        tr = [t for t in tr if j0 <= t["entry_bar"] < j1]
        mt = metrics(m, tr, j0, j1)
        if name != "EMA20/50":
            dist, pct = random_control(m, tr, j0, j1, runs=300)
            mt["rand_pct"] = pct
            mt["rand_mean"] = float(np.mean(dist)) if len(dist) else np.nan
        else:
            mt["rand_pct"] = np.nan
        mt["lev"] = leverage_sim(tr, years)
        out[name] = dict(metrics=mt, trades=tr)
        if label == "TRAIN":
            print(label, name, mt["trades"], round(mt["pf"], 3) if mt["trades"] else None,
                  round(mt.get("rand_pct", np.nan), 1) if mt["trades"] else None, flush=True)
    return out


def verdict(mt):
    ok = (mt["trades"] >= PASS["trades"] and mt["exp_pct"] > 0 and mt["pf"] >= PASS["pf"]
          and mt["maxdd"] <= PASS["maxdd"] and mt.get("rand_pct", 0) >= PASS["pct"])
    return "PASS" if ok else "FAIL"


def plot_equity(m, h1, res, j0, j1, title, path):
    fig, ax = plt.subplots(figsize=(11, 5.5))
    idx = h1.index[j0:j1]
    for name, r in res.items():
        eq, _ = equity_curve(m, r["trades"], j0, j1)
        ax.plot(idx, eq, lw=1.6 if name in ("COMBINED", "S5") else 1.0,
                ls="--" if name == "EMA20/50" else "-", label=f"{name} ({len(r['trades'])})")
    bh = m.c[j0:j1] / m.c[j0]
    ax.plot(idx, bh, color="grey", lw=0.8, alpha=0.6, label="BTC buy&hold")
    ax.set_yscale("log")
    ax.axhline(1, color="k", lw=0.5)
    ax.set_title(title)
    ax.legend(fontsize=8, ncol=3)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    force = "--force" in sys.argv
    train_only = "--train-only" in sys.argv
    log = REPORT / "test_run_log.json"
    contaminated = False
    if log.exists():
        if not force:
            print("TEST already run once (report/test_run_log.json). Use --force (results will be CONTAMINATED).")
            return
        contaminated = True
    P = json.loads((REPORT / "frozen_params.json").read_text())
    h1, h4, d1, fund, asof, m = context()
    s4, dtr, _ = get_snaps(h4, d1, P["base"], P["N"])
    periods = {"TRAIN": bar_range(h1, TRAIN_START, TRAIN_END),
               "TEST": bar_range(h1, TRAIN_END, h1.index[-1] + pd.Timedelta("1h"))}
    if train_only:
        periods.pop("TEST")
    results = {}
    computed = {}
    for label, (j0, j1) in periods.items():
        computed[label] = evaluate_period(m, h1, h4, s4, dtr, j0, j1, P, label)
    if train_only:
        print("train-only dry run done; nothing written")
        return
    # log the TEST run before anything is written or shown
    prev = json.loads(log.read_text()) if log.exists() else {"runs": []}
    prev["runs"].append(dict(utc=datetime.now(timezone.utc).isoformat(), params=P, contaminated=contaminated))
    log.write_text(json.dumps(prev, indent=2))
    for label, (j0, j1) in periods.items():
        res = computed[label]
        plot_equity(m, h1, res, j0, j1, f"{label} equity (1x, after costs & funding)",
                    REPORT / f"equity_{label.lower()}.png")
        results[label] = {k: v["metrics"] for k, v in res.items()}
        rows = []
        for k, v in res.items():
            for t in v["trades"]:
                rows.append(dict(book=k, setup=t.get("setup", k), pattern=t.get("pattern", ""),
                                 entry_time=h1.index[t["entry_bar"]], exit_time=h1.index[min(t["exit_bar"], len(h1) - 1)],
                                 dir=t["dir"], entry=t["entry"], stop=t.get("stop"), tp1=t.get("tp1"), tp2=t.get("tp2"),
                                 pnl_pct=t["pnl"] * 100, R=t["R"], mae_pct=t["mae"] * 100,
                                 consensus=t.get("consensus")))
        pd.DataFrame(rows).to_csv(REPORT / f"trades_{label.lower()}.csv", index=False)
    results["verdict_TEST"] = {k: verdict(v) for k, v in results["TEST"].items() if k != "EMA20/50"}
    results["params"] = P
    results["contaminated"] = contaminated
    results["periods"] = {k: [str(h1.index[a]), str(h1.index[b - 1])] for k, (a, b) in periods.items()}
    (REPORT / "results.json").write_text(json.dumps(results, indent=1, default=float))
    print(json.dumps(results["verdict_TEST"], indent=1))


if __name__ == "__main__":
    main()
