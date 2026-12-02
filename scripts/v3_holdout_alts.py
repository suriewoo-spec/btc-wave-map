"""SECONDARY check: engine v3 (params frozen on BTC TRAIN 2019-09..2022-12) on six altcoins
never used before (ETH SOL XRP BNB DOGE ADA), once. Also engine v2 (frozen) on the same coins
(first look) and buy&hold / 4h EMA20/50 references. Logged BEFORE any simulation.
A rerun needs --force and is labelled CONTAMINATED. Output: report/v3_alts_results.json.
"""
import json
import zlib
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import wave.backtest as B  # noqa: E402
from wave.precompute import daily_trend  # noqa: E402
from wave.v2 import param_hash, snapshots_v2  # noqa: E402
from wave.v3 import bt3  # noqa: E402
from wave.v3.data import HOLDOUT_COINS, coin_frames  # noqa: E402
from wave.v3.degrees import all_snapshots  # noqa: E402
from wave.v3.pooled import book_stats, ew_book, pct_rank, pooled_trade_stats, random_matrix  # noqa: E402

REPORT = Path(__file__).resolve().parent.parent / "report"
BASE_SIDE, SLIP_SIDE = 0.0005 + 0.0002, 0.0005 + 0.0010
RUNS = 500
LOG = REPORT / "v3_holdout_run_log.json"


def light(trs):
    keep = ("entry_bar", "exit_bar", "dir", "entry", "stop", "tp1", "tp2", "pnl", "R", "risk", "mae", "tp1_dist",
            "tp2_dist", "be", "setup", "ttype", "tp_src", "votes", "pats", "parts")
    return [{k: t[k] for k in keep if k in t} for t in trs]


def coin_job(sym):
    P3 = json.loads((REPORT / "v3_frozen_params.json").read_text())
    P2 = json.loads((REPORT / "v2_frozen_params.json").read_text())
    fr = coin_frames(sym)
    h1 = fr["h1"]
    ts = fr["perp_start"] + pd.Timedelta("14D")
    j0, j1 = int(np.searchsorted(h1.index, ts)), len(h1) - 1
    sn = all_snapshots(fr, P3["base"], P3["N"], ts, sym)
    ctx = bt3.Ctx(fr, sn)
    m = ctx.m
    ev = bt3.build_events(ctx, j0, j1)
    out = dict(sym=sym, period=[str(h1.index[j0]), str(h1.index[j1 - 1])], n_events=len(ev))
    P = {k: P3[k] for k in ("rule", "max_stop", "trig", "be", "vp")}
    books = {}
    B.SIDE = SLIP_SIDE
    books["v3_slip0.1"] = bt3.run3(ctx, ev, j0, j1, P)
    B.SIDE = BASE_SIDE
    books["v3"] = bt3.run3(ctx, ev, j0, j1, P)
    s4 = snapshots_v2(fr["h4"], P2["base"], P2["N"], f"4h_{sym}")
    dtr = daily_trend(snapshots_v2(fr["d1"], P2["base"], P2["N"], f"1d_{sym}"))
    cfg2 = dict(max_stop=P2["max_stop"], X=P2["X"], corr_kinds=tuple(P2["corr_kinds"]))
    single = B.run(m, s4, dtr, j0, j1, cfg2, mode="single")
    books["v2_S4"] = single["S4"]
    books["v2_COMBINED"] = B.run(m, s4, dtr, j0, j1, cfg2, mode="combined")["ALL"]
    books["v2_S5"] = B.run(m, s4, dtr, j0, j1, cfg2, mode="consensus")["ALL"]
    books["EMA20/50"] = B.ema_cross(m, fr["h4"], j0, j1)
    out["metrics"], out["equity"], out["random"] = {}, {}, {}
    for name, tr in books.items():
        tr = [t for t in tr if j0 <= t["entry_bar"] < j1]
        books[name] = tr
        if name.endswith("slip0.1"):
            B.SIDE = SLIP_SIDE
        out["metrics"][name] = B.metrics(m, tr, j0, j1)
        eq, _ = B.equity_curve(m, tr, j0, j1)
        B.SIDE = BASE_SIDE
        out["equity"][name] = pd.Series(eq, index=h1.index[j0:j1])
        if name in ("v3", "v2_COMBINED", "v2_S5", "v2_S4") and tr:
            out["random"][name] = random_matrix(m, tr, j0, j1, runs=RUNS, seed=zlib.crc32((sym + name).encode()) % 10**6)
    out["equity"]["buy&hold"] = pd.Series(m.c[j0:j1] / m.o[j0], index=h1.index[j0:j1])
    out["trades"] = {k: light(v) for k, v in books.items()}
    out["times"] = {k: [str(h1.index[t["entry_bar"]]) for t in v] for k, v in books.items()}
    return out


def main():
    P3 = json.loads((REPORT / "v3_frozen_params.json").read_text())
    P2 = json.loads((REPORT / "v2_frozen_params.json").read_text())
    assert param_hash(P3) == P3["hash"] and param_hash(P2) == P2["hash"]
    proto = json.loads((REPORT / "v3_protocol.json").read_text())
    prev = json.loads(LOG.read_text()) if LOG.exists() else {"runs": []}
    contaminated = bool(prev["runs"])
    if contaminated and "--force" not in sys.argv:
        print("already run once; --force labels results CONTAMINATED"); return
    prev["runs"].append(dict(utc=datetime.now(timezone.utc).isoformat(), v3_param_hash=P3["hash"], v3_params=P3,
                             v2_param_hash=P2["hash"], protocol_hash=proto["sha256_16"], coins=list(HOLDOUT_COINS),
                             contaminated=contaminated, note="first look at the 6 altcoins for v3 AND v2"))
    LOG.write_text(json.dumps(prev, indent=1, default=str))
    with ProcessPoolExecutor(6) as ex:
        res = {r["sym"]: r for r in ex.map(coin_job, HOLDOUT_COINS)}
    R = dict(label="SECONDARY reference (not the gate)", contaminated=contaminated, v3_params=P3, per_coin={}, pooled={})
    for name in ("v3", "v3_slip0.1", "v2_COMBINED", "v2_S5", "v2_S4", "EMA20/50", "buy&hold"):
        curves = {s: r["equity"][name] for s, r in res.items()}
        bk = book_stats(ew_book(curves))
        if name == "buy&hold":
            R["pooled"][name] = dict(book=bk)
            continue
        alltr = [t for r in res.values() for t in r["trades"][name]]
        pt = pooled_trade_stats(alltr)
        entry = dict(trades=pt, book=bk)
        if name in ("v3", "v2_COMBINED", "v2_S5", "v2_S4"):
            mats = [r["random"][name] for r in res.values() if name in r["random"]]
            if mats:
                M = np.concatenate(mats, axis=1)
                entry["random_pct"] = pct_rank(np.nanmean(M, axis=1), pt["exp_pct"])
        R["pooled"][name] = entry
        for s, r in res.items():
            mt = dict(r["metrics"][name])
            if name in r["random"]:
                mt["rand_pct"] = pct_rank(np.nanmean(r["random"][name], axis=1), mt["exp_pct"])
            R["per_coin"].setdefault(s, {})[name] = mt
    v = R["pooled"]["v3"]
    pcs = [R["per_coin"][s]["v3"] for s in HOLDOUT_COINS]
    n_pf = sum(1 for x in pcs if x["trades"] and x["pf"] >= 1.2)
    gate = dict(trades=v["trades"]["trades"] >= 100, exp=v["trades"]["exp_pct"] > 0, pf=v["trades"]["pf"] >= 1.3,
                random=(v.get("random_pct") or 0) >= 95, maxdd=v["book"]["maxdd"] <= 0.25, per_coin=n_pf >= 4)
    R["alt_gate"] = dict(criteria=gate, coins_pf_ge_1_2=n_pf, verdict="PASS" if all(gate.values()) else "FAIL")
    for s in HOLDOUT_COINS:
        R["per_coin"][s]["period"] = res[s]["period"]
        R["per_coin"][s]["n_events"] = res[s]["n_events"]
    (REPORT / "v3_alts_results.json").write_text(json.dumps(R, indent=1, default=float))
    rows = []
    for s, r in res.items():
        for name in ("v3", "v2_COMBINED"):
            for t, et in zip(r["trades"][name], r["times"][name]):
                rows.append(dict(coin=s, book=name, entry_time=et, dir=t["dir"], entry=t["entry"], stop=t["stop"],
                                 tp1=t["tp1"], tp2=t["tp2"], pnl_pct=t["pnl"] * 100, R=t["R"], ttype=t.get("ttype"),
                                 votes=json.dumps(t.get("votes"))))
    pd.DataFrame(rows).to_csv(REPORT / "v3_trades_alts.csv", index=False)
    fig, ax = plt.subplots(figsize=(11, 5))
    for name in ("v3", "v2_COMBINED", "EMA20/50", "buy&hold"):
        ax.plot(ew_book({s: r["equity"][name] for s, r in res.items()}), label=name, lw=1.6 if name == "v3" else 1)
    ax.set_yscale("log"); ax.grid(alpha=.3); ax.legend()
    ax.set_title("6 altcoins equal-weight book (secondary check, 1x after costs & funding)")
    fig.tight_layout(); fig.savefig(REPORT / "v3_equity_alts.png", dpi=110); plt.close(fig)
    print(json.dumps(R["alt_gate"], default=float), json.dumps(R["pooled"]["v3"], default=float))


if __name__ == "__main__":
    main()
