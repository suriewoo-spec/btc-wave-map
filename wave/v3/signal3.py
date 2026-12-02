"""current_signal_v3(): what the v3 multi-degree engine says now (JSON-ready dict).

Reads market data only. No notifications, no orders. Per-degree counts (1w/1d/4h/1h), the
best multi-degree scenarios with their nesting scores, degree votes, and the setup (if any)
with the frozen v3 parameters.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .. import backtest as B
from ..counter_v2 import counter_for
from . import bt3
from .data import btc_frames
from .nest import DEG_ORDER

ROOT = Path(__file__).resolve().parents[2]
KEYS = {"1w": "w1", "1d": "d1", "4h": "h4", "1h": "h1"}


def _params():
    p = ROOT / "report" / "v3_frozen_params.json"
    if p.exists():
        return json.loads(p.read_text())
    return dict(base=2.0, N=13, K=5, rule="any3", max_stop=0.12, trig="T1T2", be=False, vp=False, hash="unfrozen")


def _verdicts():
    out = {}
    for name, key in (("v3_walkforward.json", "BTC walk-forward (재검증)"), ("v3_alts_results.json", "altcoins")):
        p = ROOT / "report" / name
        if p.exists():
            js = json.loads(p.read_text())
            out[key] = js.get("base", {}).get("verdict") or js.get("alt_gate", {}).get("verdict")
    return out


def current_signal_v3(update: bool = False, params: dict | None = None, asof=None, frames=None) -> dict:
    P = params or _params()
    if update:
        from .. import data as D
        D.load_all(update=True)
    now = pd.Timestamp(asof) if asof is not None else pd.Timestamp.now(tz="UTC").floor("h")
    if now.tzinfo is None:
        now = now.tz_localize("UTC")
    fr = frames or btc_frames(now)
    snaps, tops = {}, {}
    for g in DEG_ORDER:
        df = fr[KEYS[g]]
        cv = counter_for(df, P["base"])
        top = cv.top_counts(len(df) - 1, N=P["N"], K=P.get("K", 5))[0]
        tops[g] = (top, df.index)
        snaps[g] = [None] * (len(df) - 1) + [top]
    ctx = bt3.Ctx(fr, snaps)
    j = len(ctx.m.c) - 1
    scen, _ = bt3.scenario_at(ctx, j, top=5)
    price = float(ctx.m.c[j])
    best = scen[0] if scen else None
    setup = None
    if best:
        chain = best["chain"]
        c1 = chain[3].c if chain[3] is not None else None
        tt = bt3.entry_type(c1)
        if tt:
            d = c1.next_dir if tt == "T1" else c1.direction
            v = bt3.votes(chain, d)
            agree = bt3.agrees(v, P["rule"]) and (tt == "T1" or P["trig"] == "T1T2")
            stop = math.exp(c1.invalidation)
            valid = d * (price - stop) > 0
            if valid and abs(price - stop) / price > P["max_stop"]:
                stop = price * (1 - d * P["max_stop"])
            hd = []
            for gi, g in ((2, "4h"), (1, "1d")):
                if chain[gi] is not None:
                    hd += [(x, g) for x in bt3._tg(chain[gi].c, d, price)]
            e = dict(d=d, hd=sorted(hd, key=lambda x: d * (x[0] - price)), h1t=bt3._tg(c1, d, price))
            tp1, tp2, src = bt3.targets_for(e, price, abs(price - stop)) if valid else (None, None, None)
            rr_ok = valid and d * (tp2 - price) >= B.MIN_RR * abs(price - stop)
            setup = dict(direction="long" if d > 0 else "short", entry_type=tt, votes=v,
                         agree_rule=P["rule"], agrees=bool(agree),
                         status="triggered" if (agree and valid and rr_ok) else ("watch" if valid else "stale"),
                         entry=round(price, 2), stop=round(stop, 2), tp1=round(tp1, 2) if tp1 else None,
                         tp2=round(tp2, 2) if tp2 else None, tp_source=src, invalidation=round(math.exp(c1.invalidation), 2),
                         from_1h_pattern=c1.sub)
    deg_counts = {g: [c.to_dict(ix) for c in top] for g, (top, ix) in tops.items()}
    scen_out = []
    for s in scen:
        scen_out.append(dict(score=round(s["score"], 2), nest={"1w-1d": s["nest"][0], "1d-4h": s["nest"][1],
                                                                "4h-1h": s["nest"][2]},
                             degrees=bt3.describe(s["chain"]),
                             votes_up=bt3.votes(s["chain"], 1), votes_down=bt3.votes(s["chain"], -1)))
    verd = _verdicts()
    return {
        "engine": "v3 multi-degree nested",
        "asof_utc": str(fr["h1"].index[-1] + pd.Timedelta("1h")),
        "price": round(price, 2),
        "direction": (setup or {}).get("direction") if setup and setup["status"] == "triggered" else None,
        "setup": "V3" if setup else None,
        "status": (setup or {}).get("status", "none"),
        "entry": (setup or {}).get("entry"), "stop": (setup or {}).get("stop"),
        "tp1": (setup or {}).get("tp1"), "tp2": (setup or {}).get("tp2"),
        "invalidation": (setup or {}).get("invalidation"),
        "setup_detail": setup,
        "scenarios": scen_out,
        "per_degree_counts": deg_counts,
        "warning": "Validation: " + ", ".join(f"{k}={v}" for k, v in verd.items())
                   + ". Research output only, not a trade instruction.",
        "params": P,
    }


if __name__ == "__main__":
    print(json.dumps(current_signal_v3(update=False), indent=1, ensure_ascii=False, default=str))
