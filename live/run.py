"""Forward PAPER-trading runner (intended to run hourly). Not an order system.

Each run:
  1. fetch the latest Binance USDT-M BTCUSDT 1h/4h (fallback Bitstamp spot) + Bitstamp daily
  2. evaluate the frozen engine (default v2) on CLOSED bars, replaying every 1h bar since the
     last run (a skipped run only delays messages; fills are still taken bar by bar)
  3. update live/state/ledger.json, append one line to live/state/signals.jsonl (append-only)
  4. send Korean ntfy messages only for changes (entry, TP/SL, invalidation, #1 count change);
     without env NTFY_TOPIC everything is printed instead (dry run)

usage: python live/run.py [--engine v2|v1] [--source auto|binance|bitstamp] [--dry-run]
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from live.engine import LiveEngine, fmt_count_line, load_caveats, load_params, load_verdicts, trig_ok  # noqa: E402
from live.notify import build_messages, send_ntfy  # noqa: E402
from live.paper import BOOKS, new_state, process  # noqa: E402

STATE_DIR = ROOT / "live" / "state"


def split_closed(df, now):
    if "close_time" in df.columns:
        closed = df[df["close_time"] <= now]
        rest = df[df["close_time"] > now]
    else:
        step = df.index[-1] - df.index[-2]
        closed = df[df.index + step <= now]
        rest = df[df.index + step > now]
    return closed[["open", "high", "low", "close", "volume"]], rest


def check_invalidation(prev_top, h1_new):
    """Did price cross the previous #1 count's invalidation during the newly processed bars?"""
    if not prev_top or h1_new.empty:
        return None
    lvl = prev_top["invalidation"]
    if prev_top["next_dir"] == "up":
        hit = h1_new[h1_new["low"] < lvl]
    else:
        hit = h1_new[h1_new["high"] > lvl]
    if hit.empty:
        return None
    return dict(key=prev_top["key"], level=lvl, time=str(hit.index[0]), line=prev_top.get("line"))


def run(engine="v2", source="auto", dry_run=False, state_dir=STATE_DIR, data=None, now=None):
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    ledger_f, log_f = state_dir / "ledger.json", state_dir / "signals.jsonl"
    prev = json.loads(ledger_f.read_text()) if ledger_f.exists() else None
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC")
    if data is None:
        from live.fetch import fetch_all
        data = fetch_all(source)
    h1, h1_rest = split_closed(data["h1"], now)
    h4, _ = split_closed(data["h4"], now)
    d1, _ = split_closed(data["d1"], now)
    P = load_params(engine)
    eng = LiveEngine(h1, h4, d1, P, engine)

    if prev is None or prev.get("engine") != engine or prev.get("params_hash", "") != P.get("hash", ""):
        state = new_state(engine, P, h1.index[-2])
        prev_for_msgs = None
    else:
        state = copy.deepcopy(prev)
        prev_for_msgs = prev
    prev_last = pd.Timestamp(state["last_bar"])
    forming = None
    if len(h1_rest):
        ft = h1_rest.index[0]
        if ft == h1.index[-1] + pd.Timedelta("1h"):
            forming = (ft, float(h1_rest["open"].iloc[0]))
    notes = process(state, eng, forming_open=forming)
    new_bars = h1[h1.index > prev_last]
    inv = check_invalidation((prev or {}).get("top"), new_bars) if prev_for_msgs else None
    if inv:
        state["last_invalidated"] = inv
    j = len(h1) - 1
    top = eng.top_summary(j)
    if top:
        top["line"] = fmt_count_line(top)
    state["top"] = top
    state["verdicts"] = load_verdicts(engine)
    state["verdict_caveats"] = load_caveats(engine)
    state["source"] = data.get("source")
    state["runs"] = state.get("runs", 0) + 1
    state["updated_utc"] = str(now)
    msgs = build_messages(prev_for_msgs, state)
    for msg in msgs:
        if dry_run:
            print("[dry-run ntfy]", json.dumps({k: msg[k] for k in ("title", "body", "priority", "tags")},
                                                ensure_ascii=False))
        else:
            send_ntfy(None, msg["title"], msg["body"], msg["priority"], msg["tags"])
    armed = []
    for s in eng.armed_at(j):
        armed.append(dict(setup=s["setup"], dir="long" if s["dir"] > 0 else "short",
                          status="triggered" if trig_ok(eng.m, j, s) else "armed", stop=round(s["stop"], 2),
                          tp1=round(s["tp1"], 2), tp2=round(s["tp2"], 2), consensus=s["consensus"],
                          s5_ok=s["consensus"] >= P["X"], pattern=s["count"].sub))
    line = dict(utc=str(now), last_closed_1h=str(h1.index[-1] + pd.Timedelta("1h")), engine=engine,
                params_hash=P.get("hash"), source=data.get("source"), price=float(h1["close"].iloc[-1]),
                top=top, setups=armed,
                open_positions=[dict(book=b, **{k: state["books"][b]["open"][k] for k in
                                                ("id", "dir", "entry", "stop_now", "tp1", "tp2", "tp1_done")})
                                for b in BOOKS if state["books"][b]["open"]],
                messages=[m["title"] for m in msgs], notes=notes)
    with open(log_f, "a", encoding="utf-8") as f:  # append-only, past lines never rewritten
        f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
    tmp = ledger_f.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1, default=str))
    os.replace(tmp, ledger_f)
    return state, msgs, line


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default=os.environ.get("WAVE_ENGINE", "v2"), choices=["v1", "v2"])
    ap.add_argument("--source", default=os.environ.get("WAVE_SOURCE", "auto"), choices=["auto", "binance", "bitstamp"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--state-dir", default=str(STATE_DIR))
    a = ap.parse_args()
    state, msgs, line = run(a.engine, a.source, a.dry_run, a.state_dir)
    print(f"[run] {line['utc']} engine={a.engine} source={line['source']} price={line['price']:.0f} "
          f"messages={len(msgs)} open={[p['book'] for p in line['open_positions']]}")


if __name__ == "__main__":
    main()
