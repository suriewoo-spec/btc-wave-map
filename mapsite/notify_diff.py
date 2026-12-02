"""Compare the previous docs/data.json with the new one and build Korean ntfy messages ONLY when
  * the #1 interpretation of a timeframe changed,
  * the previous #1's invalidation price was touched since the previous run,
  * the previous #1's target price was touched since the previous run.
When the #1 interpretation changed, the message also carries the top 3 목표 구간 (data.json zones).
Every message also carries one 청산맵 line (top estimated clusters above/below) when available.
One message per timeframe (events merged). Attachment = SITE_URL/img/<tf>.png when env SITE_URL
is set. Dry run by default: messages are printed; pass --send (and set NTFY_TOPIC) to post.

usage: python -m mapsite.notify_diff --prev old.json --new docs/data.json [--send]
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import requests

from .explain import DISCLAIMER
from .levels import zone_lines
from .liq.build import top_line as liq_line

TF_KO = {"w": "주봉", "d": "일봉", "4h": "4시간", "1h": "1시간"}


def _n(x):
    return f"{x:,.0f}" if x is not None else "-"


def _top(data, tf):
    it = ((data or {}).get("timeframes", {}).get(tf) or {}).get("interpretations") or []
    return it[0] if it else None


def _bars_since(new, t_from: int):
    """1h candles (UTC unix open time) that opened at/after t_from, from the new data."""
    c = ((new.get("timeframes") or {}).get("1h") or {}).get("candles") or []
    return [b for b in c if b["t"] >= t_from]


def touched_first(bars, p0, target, inv):
    """-> 'target' | 'invalid' | None. Same-bar touch of both counts as invalid (conservative)."""
    for b in bars:
        hi, lo = b["h"], b["l"]
        hit_i = inv is not None and (hi >= inv if inv > p0 else lo <= inv)
        hit_t = target is not None and (hi >= target if target > p0 else lo <= target)
        if hit_i:
            return "invalid"
        if hit_t:
            return "target"
    return None


def _line(it):
    if not it:
        return "-"
    return f"{it['name_ko']} ({it['view']}, 점수 {it['score']:.0f})"


def build_messages(prev: dict | None, new: dict, site_url: str | None = None) -> list[dict]:
    if not prev:
        return []
    site_url = (site_url or "").rstrip("/") or None
    t_from = int(prev.get("asof_unix") or 0)
    bars = _bars_since(new, t_from)
    msgs = []
    for tf in ("w", "d", "4h", "1h"):
        old, cur = _top(prev, tf), _top(new, tf)
        events, lines, prio, tags = [], [], 3, []
        if old:
            hit = touched_first(bars, prev["price"], (old.get("target") or {}).get("price"),
                                old["invalidation"]["price"])
            if hit == "invalid":
                events.append("무효화")
                lines.append(f"이전 1위 '{old['name_ko']}'의 무효화 가격 {_n(old['invalidation']['price'])}에 닿았습니다 → 이 해석은 폐기.")
                prio, tags = 4, tags + ["warning"]
            elif hit == "target":
                events.append("목표 도달")
                lines.append(f"이전 1위 '{old['name_ko']}'의 목표가 {_n(old['target']['price'])}에 닿았습니다 "
                             f"({old['target']['method']}).")
                prio, tags = 4, tags + ["dart"]
        if old and cur and old["id"] != cur["id"]:
            events.append("1위 해석 변경")
            lines.append(f"새 1위: {_line(cur)}")
            lines.append(f"이전 1위: {_line(old)}")
            tags = tags + ["arrows_counterclockwise"]
        if not events:
            continue
        if cur:
            tg = cur.get("target")
            lines.append(f"현재 1위 목표 {_n(tg['price']) if tg else '-'} · 무효화 {_n(cur['invalidation']['price'])}")
        if "1위 해석 변경" in events:
            lines.extend(zone_lines(new.get("zones")))
        ll = liq_line(new.get("liq"))
        if ll:
            lines.append(ll)
        lines.append(f"BTC {_n(new['price'])} · {new.get('asof_kst', '')} KST")
        lines.append(DISCLAIMER)
        m = dict(tf=tf, title=f"파동 지도 · {TF_KO[tf]} {'/'.join(events)}", body="\n".join(lines),
                 priority=prio, tags=tags)
        if site_url:
            m["attach"] = f"{site_url}/img/{tf}.png"
            m["click"] = f"{site_url}/#{tf}"
        msgs.append(m)
    return msgs


def send(msg: dict, topic: str | None, really: bool) -> bool:
    payload = dict(title=msg["title"], message=msg["body"], priority=int(msg["priority"]), tags=msg["tags"])
    for k in ("attach", "click"):
        if msg.get(k):
            payload[k] = msg[k]
    if not (really and topic):
        print("[dry-run ntfy]", json.dumps(payload, ensure_ascii=False))
        return False
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    r = requests.post(server, json=dict(topic=topic, **payload), timeout=20)
    r.raise_for_status()
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--prev", required=True)
    ap.add_argument("--new", default="docs/data.json")
    ap.add_argument("--send", action="store_true", help="actually post (needs env NTFY_TOPIC)")
    a = ap.parse_args(argv)
    pp = Path(a.prev)
    prev = json.loads(pp.read_text()) if pp.exists() and pp.stat().st_size else None
    new = json.loads(Path(a.new).read_text())
    msgs = build_messages(prev, new, os.environ.get("SITE_URL"))
    if not msgs:
        print("no change -> no message" if prev else "no previous data.json -> no message (first run)")
    for m in msgs:
        send(m, os.environ.get("NTFY_TOPIC"), a.send)
    return msgs


if __name__ == "__main__":
    main()
