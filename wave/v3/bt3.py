"""Engine v3 events, setups and backtest.

Timing (causal): at the CLOSE of 1h bar j we use the 1h snapshot of bar j and the latest
CLOSED 4h, daily and weekly bars at that moment (their own snapshots). If the best
multi-degree scenario's 1h count is an entry pattern and enough degrees agree, the entry is
the OPEN of 1h bar j+1. Stops/TPs on 1h high/low, stop first if both in one bar, gaps at the
open, half at TP1, rest at TP2 / stop (or break-even after TP1 if `be`) / 30 days. Costs:
fee 0.05% + slippage 0.02% per side (B.SIDE), funding at every stamp held through.

Entry patterns (1h count in the top scenario):
  T1 = a COMPLETE 1h correction (zigzag, flat, double/triple/combination, diametric, triangle):
       trade its implied next direction (1h wave-2/4/b/ABC end, or after a triangle's e).
  T2 = a LIVE 1h impulse with waves 1-2 done (wave 3 starting): trade its direction.
Stop = the 1h count's invalidation, capped at max_stop. TP1/TP2 = the 4h/daily counts'
Fibonacci targets of the same scenario (nearest >= 1R; next >= TP1 + 0.5R); fallbacks: the
1h count's own targets, then 1.5R / 2.5R.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .. import backtest as B
from ..extras import apply_vp, volume_profile
from .degrees import STEP, closed_index
from .nest import CORRECTIVE, DEG_ORDER, Nester, votes

RULES = ("any3", "any3+1d", "any3+4h", "all4")


def times_ns(idx: pd.DatetimeIndex):
    return idx.values.astype("datetime64[ns]").astype(np.int64)


class Ctx:
    def __init__(self, frames, snaps):
        self.f = frames
        self.snaps = snaps
        h1 = frames["h1"]
        self.m = B.build_market(h1, frames["h4"], frames["d1"], frames["fund"])
        close1 = times_ns(h1.index) + 3600 * 10**9
        self.close1 = close1
        self.of = {"1w": closed_index(frames["w1"].index, STEP["1w"], close1),
                   "1d": closed_index(frames["d1"].index, STEP["1d"], close1),
                   "4h": closed_index(frames["h4"].index, STEP["4h"], close1),
                   "1h": np.arange(len(h1))}
        self.times = {"1w": times_ns(frames["w1"].index), "1d": times_ns(frames["d1"].index),
                      "4h": times_ns(frames["h4"].index), "1h": times_ns(h1.index)}
        self.nester = Nester(self.times)
        self.vol = h1["volume"].values

    def lists_at(self, j):
        out = {}
        for g in DEG_ORDER:
            k = int(self.of[g][j])
            s = self.snaps[g]
            out[g] = (s[k] or []) if 0 <= k < len(s) else []
        return out


def entry_type(c):
    if c is None:
        return None
    if not c.live and c.kind in CORRECTIVE:
        return "T1"
    if c.live and c.kind == "impulse" and len(c.idx) == 4:
        return "T2"
    return None


def fixed_key(c):
    return (c.kind, c.sub, tuple(c.idx[:-1]) if c.live else tuple(c.idx))


def _tg(c, d, ref):
    if c is None:
        return []
    return sorted({math.exp(v) for _, v in c.targets if d * (math.exp(v) - ref) > 0},
                  key=lambda x: d * (x - ref))


def describe(chain):
    out = {}
    for g, I in zip(DEG_ORDER, chain):
        if I is None:
            out[g] = None
            continue
        c = I.c
        out[g] = dict(pattern=c.sub, family=c.kind, complete=not c.live, score=round(c.score, 1),
                      next_dir="up" if c.next_dir > 0 else "down", invalidation=round(math.exp(c.invalidation), 6))
    return out


def scenario_at(ctx: Ctx, j, top=5):
    lists = ctx.lists_at(j)
    return ctx.nester.scenarios(lists, int(ctx.close1[j]), top=top), lists


def build_events(ctx: Ctx, j0, j1):
    """Per 1h bar in [j0, j1): the event implied by the best scenario (only bars where the top
    scenario's 1h count is an entry pattern)."""
    ev = {}
    s1 = ctx.snaps["1h"]
    for j in range(j0, min(j1, len(ctx.m.c) - 1)):
        L1 = s1[j] or []
        if not any(entry_type(c) for c in L1):
            continue
        scen, _ = scenario_at(ctx, j, top=1)
        if not scen:
            continue
        top = scen[0]
        chain = top["chain"]
        c1 = chain[3].c if chain[3] is not None else None
        tt = entry_type(c1)
        if tt is None:
            continue
        d = c1.next_dir if tt == "T1" else c1.direction
        if d == 0:
            continue
        v = votes(chain, d)
        ref = float(ctx.m.c[j])
        hd = []
        for gi, g in ((2, "4h"), (1, "1d")):
            I = chain[gi]
            if I is not None:
                hd += [(x, g) for x in _tg(I.c, d, ref)]
        hd.sort(key=lambda x: d * (x[0] - ref))
        ev[j] = dict(j=j, d=int(d), ttype=tt, key=fixed_key(c1), stop=math.exp(c1.invalidation),
                     hd=hd, h1t=_tg(c1, d, ref), votes=v, nest=top["nest"], score=top["score"],
                     pats={g: (None if I is None else I.c.sub) for g, I in zip(DEG_ORDER, chain)})
    return ev


def agrees(v: dict, rule: str) -> bool:
    n = sum(1 for x in v.values() if x == 1)
    if rule == "any3":
        return n >= 3
    if rule == "any3+1d":
        return n >= 3 and v.get("1d") == 1
    if rule == "any3+4h":
        return n >= 3 and v.get("4h") == 1
    if rule == "all4":
        return n >= 4
    raise ValueError(rule)


def targets_for(e, entry, risk_abs):
    d = e["d"]
    hd = [x for x, _ in e["hd"] if d * (x - entry) >= 1.0 * risk_abs]
    src = "hd"
    if not hd:
        hd = [x for x in e["h1t"] if d * (x - entry) >= 1.0 * risk_abs]
        src = "1h"
    if not hd:
        return entry + d * 1.5 * risk_abs, entry + d * 2.5 * risk_abs, "R"
    hd.sort(key=lambda x: d * (x - entry))
    tp1 = hd[0]
    nxt = [x for x in hd[1:] if d * (x - tp1) >= 0.5 * risk_abs]
    tp2 = nxt[0] if nxt else entry + d * 1.618 * abs(tp1 - entry)
    return tp1, tp2, src


def run3(ctx: Ctx, events: dict, j0, j1, P: dict, busy0: int = -1):
    """One position at a time (entries in [j0, j1); busy0 = first free bar, e.g. after the
    previous walk-forward year's last exit). P: rule, max_stop, trig ('T1'|'T1T2'), be, vp."""
    m = ctx.m
    trades, traded, busy = [], set(), busy0
    allowed = ("T1",) if P["trig"] == "T1" else ("T1", "T2")
    for j in sorted(k for k in events if j0 <= k < j1):
        if j < busy:
            continue
        e = events[j]
        if e["ttype"] not in allowed or e["key"] in traded or not agrees(e["votes"], P["rule"]):
            continue
        k = j + 1
        if k >= len(m.o) - 1:
            break
        entry, d = m.o[k], e["d"]
        stop = e["stop"]
        if d * (entry - stop) <= 0:
            continue
        if abs(entry - stop) / entry > P["max_stop"]:
            stop = entry * (1 - d * P["max_stop"])
        risk = abs(entry - stop)
        tp1, tp2, src = targets_for(e, entry, risk)
        if P.get("vp"):
            vp = volume_profile(m, ctx.vol, k, 7)
            stop, tp1, tp2, skip = apply_vp(vp, d, entry, stop, tp1, tp2, P["max_stop"], {"tp": True, "filt": True,
                                                                                         "filt_x": 1.0})
            if skip or d * (tp1 - entry) <= 0:
                continue
            if d * (tp2 - tp1) < 0:
                tp2 = tp1
        if d * (tp2 - entry) < B.MIN_RR * risk:
            continue
        tr = B.simulate_trade(m, k, d, stop, tp1, tp2, be=P["be"])
        if tr is None:
            continue
        tr.update(setup="V3", ttype=e["ttype"], key=e["key"], tp_src=src, votes=e["votes"], pats=e["pats"],
                  nest=e["nest"])
        trades.append(tr)
        traded.add(e["key"])
        busy = tr["exit_bar"] + 1
    return trades
