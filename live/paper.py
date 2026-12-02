"""Paper ledger: open/close paper positions per book from 1h bars, exactly like the backtest.

Books: S1, S2, S3, S4 (each its own position) and S5 (consensus filter + half at TP1 then
stop to break-even). Rules mirrored from wave/backtest.py:
  * trigger on a CLOSED 1h bar -> fill at the NEXT 1h bar's open (pending if not known yet)
  * stop capped at max_stop from the fill; skip if reward to TP2 < 1x risk (MIN_RR)
  * in a bar where stop and target are both touched, the STOP is assumed first (conservative)
  * gaps through a level fill at the open; half off at TP1, rest at TP2 / stop / 30 days
  * cost 0.05% fee + 0.02% slippage per side; funding is NOT applied in the paper ledger
A skipped run is harmless: every closed 1h bar after `last_bar` is replayed in order.
"""
from __future__ import annotations

import pandas as pd

from wave.backtest import MAX_HOLD, MIN_RR

SIDE = 0.0005 + 0.0002
BOOKS = ("S1", "S2", "S3", "S4", "S5")


def new_state(engine, P, last_bar):
    return {"version": 1, "engine": engine, "params_hash": P.get("hash", ""), "last_bar": str(last_bar),
            "books": {b: {"open": None, "pending": None, "busy_until": None, "traded_keys": []} for b in BOOKS},
            "closed": [], "stats": {b: empty_stats() for b in BOOKS}, "top": None, "last_invalidated": None,
            "seq": 0, "source": None, "runs": 0}


def empty_stats():
    return {"trades": 0, "wins": 0, "sum_pnl_pct": 0.0, "gross_win_pct": 0.0, "gross_loss_pct": 0.0, "pf": None}


def _px(level, o, d, adverse):
    """Fill price for a level touched in a bar that opened at o (gap -> open)."""
    if adverse:
        return o if d * (o - level) < 0 else level
    return o if d * (o - level) > 0 else level


def step_position(pos, bar):
    """Advance one open position through one 1h bar. bar = dict(time, open, high, low, close).
    Mutates pos; returns list of fill events (dicts)."""
    d = pos["dir"]
    o, h, l, c, t = bar["open"], bar["high"], bar["low"], bar["close"], bar["time"]
    adv_hit = (lambda lvl: l <= lvl) if d > 0 else (lambda lvl: h >= lvl)
    fav_hit = (lambda lvl: h >= lvl) if d > 0 else (lambda lvl: l <= lvl)
    ev = []

    def close_part(size, price, why):
        pnl = size * (d * (price / pos["entry"] - 1) - 2 * SIDE)
        pos["realized"] += pnl
        pos["remaining"] = round(pos["remaining"] - size, 10)
        ev.append(dict(type=why, time=str(t), price=price, size=size, pnl_part=pnl))

    if not pos["tp1_done"]:
        if adv_hit(pos["stop"]):
            close_part(pos["remaining"], _px(pos["stop"], o, d, True), "SL")
        elif fav_hit(pos["tp1"]):
            close_part(0.5, _px(pos["tp1"], o, d, False), "TP1")
            pos["tp1_done"] = True
            pos["stop_now"] = pos["entry"] if pos["be"] else pos["stop"]
            if fav_hit(pos["tp2"]):  # same bar: TP2 may also fill (stop for the rest from next bar)
                close_part(pos["remaining"], _px(pos["tp2"], o, d, False), "TP2")
    else:
        if adv_hit(pos["stop_now"]):
            close_part(pos["remaining"], _px(pos["stop_now"], o, d, True), "BE" if pos["be"] else "SL")
        elif fav_hit(pos["tp2"]):
            close_part(pos["remaining"], _px(pos["tp2"], o, d, False), "TP2")
    pos["bars_held"] += 1
    if pos["remaining"] > 1e-9 and pos["bars_held"] > MAX_HOLD:
        close_part(pos["remaining"], c, "TIME")
    pos["last_time"] = str(t)
    return ev


def open_position(state, book, order, entry_price, entry_time, max_stop):
    """Turn a triggered order into a position at the fill price, or None if it no longer qualifies."""
    d = order["dir"]
    stop = order["stop"]
    if d * (entry_price - stop) <= 0 or d * (order["tp1"] - entry_price) <= 0:
        return None
    if abs(entry_price - stop) / entry_price > max_stop:
        stop = entry_price * (1 - d * max_stop)
    if d * (order["tp2"] - entry_price) < MIN_RR * abs(entry_price - stop):
        return None
    state["seq"] += 1
    return dict(id=f"{book}-{state['seq']}", book=book, setup=order["setup"], dir=d, entry=entry_price,
                entry_time=str(entry_time), stop=stop, stop_now=stop, tp1=order["tp1"], tp2=order["tp2"],
                invalidation=order["invalidation"], be=(book == "S5"), tp1_done=False, remaining=1.0,
                realized=0.0, bars_held=0, pattern=order.get("pattern"), count_line=order.get("count_line"),
                trigger_time=order["trigger_time"], key=order["key"], events=[])


def record_close(state, pos):
    s = state["stats"][pos["book"]]
    pnl = pos["realized"]
    s["trades"] += 1
    s["wins"] += int(pnl > 0)
    s["sum_pnl_pct"] += pnl * 100
    if pnl > 0:
        s["gross_win_pct"] += pnl * 100
    else:
        s["gross_loss_pct"] += -pnl * 100
    s["pf"] = round(s["gross_win_pct"] / s["gross_loss_pct"], 3) if s["gross_loss_pct"] > 0 else None
    out = {k: v for k, v in pos.items()}
    out["exit_time"] = pos["events"][-1]["time"] if pos["events"] else pos.get("last_time")
    out["pnl_pct"] = round(pnl * 100, 4)
    state["closed"].append(out)


def bar_at(h1, j):
    return dict(time=h1.index[j], open=float(h1["open"].iloc[j]), high=float(h1["high"].iloc[j]),
                low=float(h1["low"].iloc[j]), close=float(h1["close"].iloc[j]))


def process(state, eng, forming_open=None, now=None, max_replay=24 * 30):
    """Replay all closed 1h bars after state['last_bar'] through the ledger.
    eng: live.engine.LiveEngine on CLOSED bars. forming_open: (time, open) of the bar after the
    last closed one, if the exchange already returned it (lets a trigger fill immediately)."""
    from live.engine import fmt_count_line, trig_ok
    h1, m, P = eng.h1, eng.m, eng.P
    last = pd.Timestamp(state["last_bar"])
    j_start = int(h1.index.searchsorted(last, side="right"))
    notes = []
    if j_start == 0 and len(h1) and h1.index[0] > last:
        notes.append(f"gap: state last_bar {last} older than fetched window; positions advanced from {h1.index[0]}")
    if len(h1) - j_start > max_replay:
        j_start = len(h1) - max_replay
        notes.append(f"gap: replay capped to last {max_replay} bars")
    for j in range(j_start, len(h1)):
        bar = bar_at(h1, j)
        # 1) fills on this bar: pending entries at its open, then exits on its range
        for b in BOOKS:
            bk = state["books"][b]
            if bk["pending"] is not None and bk["open"] is None:
                _fill(state, b, bar["time"], bar["open"], P["max_stop"])
            pos = bk["open"]
            if pos is not None and pd.Timestamp(pos["entry_time"]) <= bar["time"]:
                ev = step_position(pos, bar)
                pos["events"].extend(ev)
                if pos["remaining"] <= 1e-9:
                    record_close(state, pos)
                    bk["open"] = None
                    bk["busy_until"] = str(bar["time"] + pd.Timedelta("1h"))
        # 2) triggers at this bar's close (setups usable at the close of bar j)
        armed = eng.armed_at(j)
        top = eng.top_summary(j)
        for s in armed:
            for b in (s["setup"], "S5"):
                if b == "S5" and s["consensus"] < P["X"]:
                    continue
                bk = state["books"][b]
                key = "|".join(map(str, s["key"]))
                if bk["open"] is not None or bk["pending"] is not None or key in bk["traded_keys"]:
                    continue
                if bk["busy_until"] and bar["time"] < pd.Timestamp(bk["busy_until"]):
                    continue
                if not trig_ok(m, j, s):
                    continue
                bk["pending"] = dict(setup=s["setup"], dir=s["dir"], stop=s["stop"], tp1=s["tp1"], tp2=s["tp2"],
                                     invalidation=s["stop"], key=key, trigger_time=str(bar["time"] + pd.Timedelta("1h")),
                                     pattern=s["count"].sub, consensus=s["consensus"],
                                     count_line=fmt_count_line(top))
                bk["traded_keys"].append(key)
        state["last_bar"] = str(bar["time"])
    # 3) a trigger on the last closed bar fills at the forming bar's open if already known
    if forming_open is not None:
        ft, fo = forming_open
        for b in BOOKS:
            bk = state["books"][b]
            if bk["pending"] is not None and bk["open"] is None:
                _fill(state, b, ft, fo, P["max_stop"])
    return notes


def _fill(state, b, t, price, max_stop):
    """Fill a pending order; if it no longer qualifies (backtest: `continue`), the structure
    stays tradable later, so its key is released."""
    bk = state["books"][b]
    order = bk["pending"]
    bk["pending"] = None
    pos = open_position(state, b, order, float(price), pd.Timestamp(t), max_stop)
    if pos is None:
        if order["key"] in bk["traded_keys"]:
            bk["traded_keys"].remove(order["key"])
        return None
    bk["open"] = pos
    return pos
