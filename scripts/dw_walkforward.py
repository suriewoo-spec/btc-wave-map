"""PRIMARY dw validation: BTC anchored walk-forward 2017..2026 (재검증, 이미 본 데이터 재사용).

Per report/dw_protocol.json. Variants A/B (daily setups, with/without weekly filter, 4-config grid
tuned per fold), C/D (weekly+daily regime, no parameters). Logs the run BEFORE simulating;
refuses a rerun unless --force (then labelled CONTAMINATED).
Writes report/dw_results.json ("btc" + "current"), report/dw_trades_btc.csv, report/dw_equity_btc.png.
"""
import itertools
import json
import math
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
from wave.dw import engine as E  # noqa: E402
from wave.dw.data import load_ctx  # noqa: E402
from wave.v3.dsr import dsr  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report"
BASE_SIDE, SLIP_SIDE = 0.0005 + 0.0002, 0.0005 + 0.0010
N_TRIALS = 510
MC = 1000
GRID = [dict(max_stop=m, half_tp1=h) for m, h in itertools.product((0.15, 0.25), (True, False))]
LABEL = "재검증(이미 본 데이터 재사용)"


def jy(ctx, y):
    return int(np.searchsorted(ctx.idx, pd.Timestamp(f"{y}-01-01", tz="UTC")))


def pick(rows, years):
    for mn in (3 * years, 1.5 * years):
        ok = [r for r in rows if r["trades"] >= mn]
        if ok:
            return max(ok, key=lambda r: (r["pf"], r["exp"])), mn
    return max(rows, key=lambda r: (r["trades"], r["pf"] if r["pf"] == r["pf"] else -1)), 0


def clean(x):
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, (np.floating, float)):
        v = float(x)
        return None if (math.isnan(v) or math.isinf(v)) else v
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def wf_setups(ctx, weekly, side, J0, n):
    stitched, folds, busy = [], [], -1
    for Y1 in range(2017, 2027):
        a, b = jy(ctx, Y1), (jy(ctx, Y1 + 1) if Y1 < 2026 else n)
        yrs = (a - J0) / 365.25
        rows = []
        for P in GRID:
            s = E.stats(ctx, E.run_setups(ctx, J0, a, P, weekly, side=side), J0, a, side=side)
            rows.append(dict(P, trades=s["trades"], pf=s["pf"], exp=s["exp"]))
        best, mn = pick(rows, yrs)
        P = dict(max_stop=best["max_stop"], half_tp1=best["half_tp1"])
        tr = E.run_setups(ctx, a, b, P, weekly, busy0=busy, side=side)
        if tr:
            busy = tr[-1]["exit_bar"]
        for t in tr:
            t["year"] = Y1
        stitched += tr
        folds.append(dict(year=Y1, params=P, tune_trades=best["trades"], tune_pf=best["pf"], min_trades=mn,
                          tune_rows=rows, oos=E.stats(ctx, tr, a, b, side=side)))
    return stitched, folds


def regime_oos(ctx, long_only, side, a0, n):
    tr = E.run_regime(ctx, a0, n, long_only=long_only, side=side)
    for t in tr:
        t["year"] = int(ctx.idx[t["entry_bar"]].year)
    return tr


def yearly_returns(ctx, eq, a0):
    s = pd.Series(eq, index=ctx.idx[a0:a0 + len(eq)])
    out = {}
    prev = 1.0
    for y, g in s.groupby(s.index.year):
        out[int(y)] = float(g.iloc[-1] / prev - 1)
        prev = g.iloc[-1]
    return out


def random_pct(ctx, trades, kind, side, n):
    rng = np.random.default_rng(20261202)
    years = sorted({t["year"] for t in trades})
    dist = np.empty(MC)
    for r in range(MC):
        vals = []
        for y in years:
            tY = [t for t in trades if t["year"] == y]
            a, b = jy(ctx, y), (jy(ctx, y + 1) if y < 2026 else n)
            f = E.random_setups if kind == "setups" else E.random_regime
            vals += f(ctx, tY, a, b, rng, side=side)
        dist[r] = np.mean(vals) if vals else np.nan
    actual = float(np.mean([t["pnl"] for t in trades]))
    d = dist[~np.isnan(dist)]
    return dict(runs=MC, pct=float((d < actual).mean() * 100), mean=float(d.mean()), p95=float(np.percentile(d, 95)),
                actual=actual)


def trend_v11(a_ts):
    level, parts = 1.0, []
    for p in ("HOLDOUT", "TRAIN", "CONTAM"):
        d = pickle.loads((ROOT / "trend/results" / f"{p}.pkl").read_bytes())
        s = d["eqs"]["V11_voltarget_on_best"]
        s = s[s.index >= a_ts]
        if not len(s):
            continue
        parts.append(s / s.iloc[0] * level)
        level = parts[-1].iloc[-1]
    eq = pd.concat(parts).resample("1D").last().dropna()
    yearly = {}
    for f in ("HOLDOUT", "TRAIN", "CONTAM"):
        df = pd.read_csv(ROOT / "trend/results" / f"{f}_yearly.csv")
        for _, r in df.iterrows():
            yearly[int(r["time"])] = float(r["V11_voltarget_on_best"])
    v = eq.values
    return dict(total=float(v[-1] - 1), maxdd=float((1 - v / np.maximum.accumulate(v)).max()),
                yearly={y: yearly[y] for y in yearly if y >= 2017},
                note="trend/results equities chained: Bitstamp 2017-01..2019-08-31, gap (flat) 2019-09..2020-03, Binance 2020-04.."), eq


def variant_block(ctx, name, trades, folds, a0, n, side, kind, gate=True):
    st = E.stats(ctx, trades, a0, n, side=side)
    eq = E.equity(ctx, trades, a0, n, side=side)
    res = dict(stitched=st, folds=folds, yearly_ret=yearly_returns(ctx, eq, a0),
               yearly_trades={y: E.stats(ctx, [t for t in trades if t["year"] == y], jy(ctx, y),
                                         jy(ctx, y + 1) if y < 2026 else n, side=side) for y in range(2017, 2027)})
    if not gate:
        return res, eq
    res["random"] = random_pct(ctx, trades, kind, side, n) if trades else None
    res["leverage"] = B.leverage_sim(trades, (n - a0) / 365.25, levs=(1, 2, 3)) if trades else None
    res["by_setup"] = {}
    for sname in sorted({t.get("setup", "regime") for t in trades}):
        sub = [t for t in trades if t.get("setup", "regime") == sname]
        p = np.array([t["pnl"] for t in sub])
        res["by_setup"][sname] = dict(trades=len(sub), exp=float(p.mean()),
                                      pf=float(p[p > 0].sum() / -p[p <= 0].sum()) if (p <= 0).any() else None)
    res["positive_years"] = sum(1 for y, v in res["yearly_ret"].items() if v > 0)
    return res, eq


def main():
    proto = json.loads((REPORT / "dw_protocol.json").read_text())
    log = REPORT / "dw_run_log.json"
    prev = json.loads(log.read_text()) if log.exists() else {"runs": []}
    rerun = any(r["what"] == "btc_walkforward" and r.get("completed") for r in prev["runs"])
    crashed_before = any(r["what"] == "btc_walkforward" and not r.get("completed") for r in prev["runs"])
    if rerun and "--force" not in sys.argv:
        print("BTC walk-forward already run; --force labels it CONTAMINATED"); return
    prev["runs"].append(dict(utc=datetime.now(timezone.utc).isoformat(), what="btc_walkforward",
                             protocol_hash=proto["sha256_16"], rerun=rerun,
                             label=LABEL + (" CONTAMINATED" if rerun else ""),
                             note="retry after an earlier crash that produced no results" if crashed_before else ""))
    log.write_text(json.dumps(prev, indent=1, ensure_ascii=False))

    ctx, fr, ts = load_ctx("BTCUSDT")
    n = ctx.n
    J0, a0 = jy(ctx, 2014), jy(ctx, 2017)
    out = dict(label=LABEL, protocol_hash=proto["sha256_16"], rerun=rerun, data_last_daily=str(ctx.idx[-1]),
               oos_span=[str(ctx.idx[a0]), str(ctx.idx[-1])], n_trials=N_TRIALS)
    curves, all_trades = {}, {}
    for side_name, side in (("base", BASE_SIDE), ("slip0.1", SLIP_SIDE)):
        E.SIDE = side
        B.SIDE = side
        blk = {}
        for v in ("A", "B", "C", "D"):
            if v in ("A", "B"):
                tr, folds = wf_setups(ctx, v == "A", side, J0, n)
                kind = "setups"
            else:
                tr, folds = regime_oos(ctx, v == "D", side, a0, n), None
                kind = "regime"
            res, eq = variant_block(ctx, v, tr, folds, a0, n, side, kind, gate=(side_name == "base"))
            blk[v] = res
            if side_name == "base":
                curves[v], all_trades[v] = eq, tr
            print("done", side_name, v, flush=True)  # no numbers printed until the run completes
        out[side_name] = blk
    E.SIDE = B.SIDE = BASE_SIDE

    # DSR: trial Sharpe variance over the 10 configs on 2014..end
    srs = []
    cfgs = [("A", P) for P in GRID] + [("B", P) for P in GRID] + [("C", None), ("D", None)]
    for v, P in cfgs:
        tr = E.run_setups(ctx, J0, n, P, v == "A") if v in ("A", "B") else E.run_regime(ctx, J0, n, v == "D")
        r = np.array([t["pnl"] for t in tr])
        if len(r) > 2 and r.std(ddof=1) > 0:
            srs.append(float(r.mean() / r.std(ddof=1)))
    out["trial_sr"] = srs
    var_sr = float(np.var(srs, ddof=1))
    for v in ("A", "B", "C", "D"):
        res, tr = out["base"][v], all_trades[v]
        st = res["stitched"]
        res["dsr"] = dsr([t["pnl"] for t in tr], var_sr, N_TRIALS) if len(tr) > 2 else None
        g = dict(trades=st["trades"] >= 30, exp=(st["exp"] or 0) > 0, pf=(st["pf"] or 0) >= 1.3,
                 maxdd=st["maxdd"] <= 0.25, random=bool(res["random"] and res["random"]["pct"] >= 95),
                 dsr=bool(res["dsr"] and (res["dsr"]["dsr"] or 0) >= 0.95))
        res["gate"] = g
        res["verdict"] = "PASS" if all(g.values()) else "FAIL"

    # references on the same OOS span
    c, o = ctx.c, ctx.o
    bh = c[a0:n] / o[a0]
    out["ref_bh"] = dict(total=float(bh[-1] - 1), maxdd=float((1 - bh / np.maximum.accumulate(bh)).max()),
                         cagr=float(bh[-1] ** (365.25 / (n - a0)) - 1), yearly=yearly_returns(ctx, bh, a0))
    v11, v11eq = trend_v11(ctx.idx[a0])
    out["ref_trend_v11"] = v11

    # trades csv
    rows = []
    for v, tr in all_trades.items():
        for t in tr:
            rows.append(dict(variant=v, year=t["year"], setup=t.get("setup", "regime"), pattern=t.get("pattern", ""),
                             dir=t["dir"], entry_date=str(ctx.idx[t["entry_bar"]].date()),
                             exit_date=str(ctx.idx[min(t["exit_bar"], n - 1)].date()), hold_days=t["hold"],
                             entry=round(t["entry"], 2), stop=round(t["stop"], 2),
                             tp1=round(t.get("tp1", float("nan")), 2), tp2=round(t.get("tp2", float("nan")), 2),
                             exit_type=t["exit_type"], pnl_pct=round(t["pnl"] * 100, 3), R=round(t["R"], 3),
                             mae_pct=round(t["mae"] * 100, 2)))
    pd.DataFrame(rows).to_csv(REPORT / "dw_trades_btc.csv", index=False)

    # chart
    x = ctx.idx[a0:n]
    fig, ax = plt.subplots(figsize=(11, 5.5))
    names = {"A": "A daily setups + weekly filter", "B": "B daily setups, no weekly", "C": "C regime long/short",
             "D": "D regime long-only"}
    for v in ("A", "B", "C", "D"):
        ax.plot(x, curves[v], lw=1.3, label=f"{names[v]} ({out['base'][v]['stitched']['trades']} trades)")
    ax.plot(x, bh, color="grey", lw=0.9, label="BTC buy&hold")
    ax.plot(v11eq.index, v11eq.values, color="black", ls="--", lw=0.9, label="trend V11 (4h EMA20/50 LF + vol target)")
    ax.set_yscale("log"); ax.grid(alpha=.3); ax.legend(fontsize=8)
    ax.set_title("BTC daily+weekly wave strategy, walk-forward OOS 2017-2026 (re-validation on already-seen data), 1x after costs")
    fig.tight_layout(); fig.savefig(REPORT / "dw_equity_btc.png", dpi=110); plt.close(fig)

    out["current"] = current_reading(ctx, fr, out, all_trades)
    path = REPORT / "dw_results.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    old["btc"] = clean(out)
    old["current"] = old["btc"].pop("current")
    path.write_text(json.dumps(old, indent=1, ensure_ascii=False))
    prev["runs"][-1]["completed"] = datetime.now(timezone.utc).isoformat()
    log.write_text(json.dumps(prev, indent=1, ensure_ascii=False))
    print(json.dumps({v: dict(verdict=out["base"][v]["verdict"], gate=out["base"][v]["gate"]) for v in "ABCD"},
                     default=str, indent=1))


def current_reading(ctx, fr, out, all_trades):
    k = ctx.n - 1
    w = ctx.w_of[k]
    widx, didx = fr["w1"].index, ctx.idx
    cur = dict(asof_daily_close=str(didx[k] + pd.Timedelta("1D")), last_weekly_bar=str(widx[w]),
               btc_close=float(ctx.c[k]))
    cur["weekly_top"] = [c.to_dict(widx) for c in (ctx.sw[w] or [])[:3]]
    cur["daily_top"] = [c.to_dict(didx) for c in (ctx.sd[k] or [])[:3]]
    reg = ctx.regime(k)
    cur["regime_C"] = reg
    cur["regime_D"] = max(reg, 0)
    for v in ("A", "B"):
        P = out["base"][v]["folds"][-1]["params"]
        ss, wdir = E.armed_setups(ctx, k, v == "A")
        lst = []
        for s in sorted(ss, key=lambda s: s["rank"]):
            stop = s["stop"]
            ref = ctx.c[k]
            if abs(ref - stop) / ref > P["max_stop"]:
                stop = ref * (1 - s["dir"] * P["max_stop"])
            lvl = (ctx.piv_hi[k] if s["dir"] > 0 else ctx.piv_lo[k]) if s["trig"] == "pivot" else \
                math.exp(E.line_value(s["line"], k + 1))
            lst.append(dict(setup=s["setup"], dir=s["dir"], pattern=s["count"].sub, trigger_type=s["trig"],
                            trigger_level=float(lvl), triggered_at_close=bool(E.triggered(ctx, k, s)),
                            stop=float(stop), tp1=float(s["tp1"]), tp2=float(E._weekly_tp2(ctx.wtop(k), s["dir"],
                                                                                            s["tp1"], s["tp2"]))))
        cur[f"setups_{v}"] = dict(params=P, weekly_dir=wdir, armed=lst)
    cur["open_positions"] = {}
    for v, tr in all_trades.items():
        if tr and tr[-1]["exit_type"] == "open":
            t = tr[-1]
            cur["open_positions"][v] = dict(dir=t["dir"], entry_date=str(didx[t["entry_bar"]].date()),
                                            entry=float(t["entry"]), stop=float(t["stop"]),
                                            tp1=float(t.get("tp1", float("nan"))), tp2=float(t.get("tp2", float("nan"))),
                                            unrealized_pct=float(t["pnl"] * 100))
    return cur


if __name__ == "__main__":
    main()
