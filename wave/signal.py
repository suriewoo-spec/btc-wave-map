"""current_signal(): what the frozen engine says right now, as JSON-ready dict.

This only READS market data. It does not send notifications and does not place orders.
(Later ntfy wiring should call current_signal() and decide what to push.)
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from . import data as D
from .backtest import MIN_RR, build_market, _trigger
from .counter import top_counts
from .precompute import closed, mults
from .setups import line_value, setups_from_counts
from .zigzag import multi_zigzag

ROOT = Path(__file__).resolve().parent.parent


def _frozen():
    return json.loads((ROOT / "report" / "frozen_params.json").read_text())


def _verdicts():
    p = ROOT / "report" / "results.json"
    if p.exists():
        return json.loads(p.read_text()).get("verdict_TEST", {})
    return {}


def current_signal(update: bool = True, params: dict | None = None, asof=None) -> dict:
    P = params or _frozen()
    d = D.load_all(update=update)
    now = pd.Timestamp(asof) if asof is not None else pd.Timestamp.utcnow()
    h1, h4 = closed(d["1h"], now), closed(d["4h"], now)
    d1 = d["1d"][d["1d"].index + pd.Timedelta("1D") <= now]
    fund = d["funding"][d["funding"].index <= now]

    zz4 = multi_zigzag(h4, mults(P["base"]))
    k4 = len(h4) - 1
    top, _ = top_counts(zz4, k4, N=P["N"], K=P.get("K", 5))
    zzd = multi_zigzag(d1, mults(P["base"]))
    topd, _ = top_counts(zzd, len(d1) - 1, N=P["N"], K=P.get("K", 5))
    dtrend = topd[0].next_dir if topd else 0

    m = build_market(h1.iloc[-3000:], h4, d1, fund)
    j = len(m.c) - 1
    price = float(m.c[j])
    armed = setups_from_counts(top, k4, dtrend, P)
    verd = _verdicts()
    setups = []
    for s in armed:
        dd = s["dir"]
        stop = s["stop"]
        if abs(price - stop) / price > P["max_stop"]:
            stop = price * (1 - dd * P["max_stop"])
        valid = dd * (price - s["stop"]) > 0 and dd * (s["tp1"] - price) > 0
        rr_ok = valid and dd * (s["tp2"] - price) >= MIN_RR * abs(price - stop)
        if s["trig"] == "pivot":
            lvl = m.piv_hi[j] if dd > 0 else m.piv_lo[j]
            trigger_level = None if np.isnan(lvl) else float(lvl)
        else:
            trigger_level = math.exp(line_value(s["line"], m.x4[j]))
        fired = bool(valid and _trigger(m, j, s))
        setups.append(dict(setup=s["setup"], direction="long" if dd > 0 else "short",
                           status="triggered" if (fired and rr_ok) else ("armed" if valid else "stale"),
                           trigger_level=round(trigger_level, 2) if trigger_level else None,
                           entry=round(price, 2) if fired else (round(trigger_level, 2) if trigger_level else None),
                           stop=round(stop, 2), tp1=round(s["tp1"], 2), tp2=round(s["tp2"], 2),
                           invalidation=round(s["stop"], 2), rr_ok=bool(rr_ok), consensus=s["consensus"],
                           s5_ok=s["consensus"] >= P["X"], from_pattern=s["count"].sub,
                           backtest_verdict=verd.get(s["setup"], "n/a")))
    pick = None
    order = sorted(setups, key=lambda x: (x["status"] != "triggered", not x["s5_ok"], x["status"] != "armed"))
    if order and order[0]["status"] in ("triggered", "armed"):
        pick = order[0]
    return {
        "asof_utc": str(h1.index[-1] + pd.Timedelta("1h")),
        "last_4h_close": str(h4.index[-1] + pd.Timedelta("4h")),
        "price": round(price, 2),
        "direction": (pick or {}).get("direction"),
        "setup": (pick or {}).get("setup"),
        "status": (pick or {}).get("status", "none"),
        "entry": (pick or {}).get("entry"),
        "stop": (pick or {}).get("stop"),
        "tp1": (pick or {}).get("tp1"),
        "tp2": (pick or {}).get("tp2"),
        "invalidation": (pick or {}).get("invalidation") or (round(math.exp(top[0].invalidation), 2) if top else None),
        "higher_degree_trend": "up" if dtrend > 0 else ("down" if dtrend < 0 else "n/a"),
        "consensus_up": sum(1 for c in top if c.next_dir > 0),
        "consensus_down": sum(1 for c in top if c.next_dir < 0),
        "setups": setups,
        "top_counts": [c.to_dict(h4.index) for c in top],
        "daily_top_counts": [c.to_dict(d1.index) for c in topd[:3]],
        "warning": "Backtest go-live gate: " + ", ".join(f"{k}={v}" for k, v in verd.items())
                   + ". Research output only, not a trade instruction.",
        "params": P,
    }


if __name__ == "__main__":
    print(json.dumps(current_signal(update=True), indent=1, ensure_ascii=False))
