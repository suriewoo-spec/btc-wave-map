"""REFERENCE (not gated): dw variants on 6 altcoins with params frozen on BTC entries 2014..2022.
Logged once in report/dw_run_log.json; rerun needs --force (CONTAMINATED). Adds "alts" to report/dw_results.json."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import wave.backtest as B  # noqa: E402
from wave.dw import engine as E  # noqa: E402
from wave.dw.data import load_ctx  # noqa: E402
from scripts.dw_walkforward import GRID, REPORT, clean, jy, pick  # noqa: E402

COINS = ("ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT", "ADAUSDT")


def frozen_btc():
    ctx, _, _ = load_ctx("BTCUSDT")
    J0, a = jy(ctx, 2014), jy(ctx, 2023)
    out = {}
    for v in ("A", "B"):
        rows = []
        for P in GRID:
            s = E.stats(ctx, E.run_setups(ctx, J0, a, P, v == "A"), J0, a)
            rows.append(dict(P, trades=s["trades"], pf=s["pf"], exp=s["exp"]))
        best, _ = pick(rows, (a - J0) / 365.25)
        out[v] = dict(max_stop=best["max_stop"], half_tp1=best["half_tp1"])
    return out


def main():
    proto = json.loads((REPORT / "dw_protocol.json").read_text())
    log = REPORT / "dw_run_log.json"
    prev = json.loads(log.read_text())
    rerun = any(r["what"] == "alts_reference" and r.get("completed") for r in prev["runs"])
    if rerun and "--force" not in sys.argv:
        print("alts already run"); return
    PF = frozen_btc()
    prev["runs"].append(dict(utc=datetime.now(timezone.utc).isoformat(), what="alts_reference",
                             protocol_hash=proto["sha256_16"], frozen_params=PF, rerun=rerun))
    log.write_text(json.dumps(prev, indent=1, ensure_ascii=False))
    res = dict(frozen_params=PF, coins={}, pooled={})
    pooled = {v: [] for v in "ABCD"}
    for sym in COINS:
        ctx, fr, ts = load_ctx(sym)
        a, n = int(np.searchsorted(ctx.idx, ts)), ctx.n
        r = dict(start=str(ctx.idx[a].date()), bh=float(ctx.c[n - 1] / ctx.o[a] - 1))
        bh = ctx.c[a:n] / ctx.o[a]
        r["bh_maxdd"] = float((1 - bh / np.maximum.accumulate(bh)).max())
        for v in "ABCD":
            tr = E.run_setups(ctx, a, n, PF[v], v == "A") if v in "AB" else E.run_regime(ctx, a, n, v == "D")
            r[v] = E.stats(ctx, tr, a, n)
            pooled[v] += tr
        res["coins"][sym] = r
        print("done", sym, flush=True)
    for v in "ABCD":
        p = np.array([t["pnl"] for t in pooled[v]])
        res["pooled"][v] = dict(trades=len(p), exp=float(p.mean()) if len(p) else None,
                                pf=float(p[p > 0].sum() / -p[p <= 0].sum()) if (p <= 0).any() else None,
                                coins_pf_ge_1_2=sum(1 for s in COINS if (res["coins"][s][v]["pf"] or 0) >= 1.2),
                                coins_beat_bh=sum(1 for s in COINS if res["coins"][s][v]["total"] > res["coins"][s]["bh"]))
    path = REPORT / "dw_results.json"
    allr = json.loads(path.read_text())
    allr["alts"] = clean(res)
    path.write_text(json.dumps(allr, indent=1, ensure_ascii=False))
    prev["runs"][-1]["completed"] = datetime.now(timezone.utc).isoformat()
    log.write_text(json.dumps(prev, indent=1, ensure_ascii=False))
    print(json.dumps(clean(res), indent=1))


if __name__ == "__main__":
    main()
