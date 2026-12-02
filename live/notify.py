"""Korean ntfy messages, sent ONLY when something changed between two ledger states.

build_messages(prev_state, new_state) -> list of dict(title, body, priority, tags, book)
send_ntfy(topic, title, body, priority, tags): topic=None reads env NTFY_TOPIC; if that is
missing too, the message is printed to stdout (dry run). No topic is hard-coded.
"""
from __future__ import annotations

import json
import os

import requests

TAG = "모의매매·검증 안 됨"
NAMES = {"S1": "S1 3파 진입", "S2": "S2 조정 끝 추세 복귀", "S3": "S3 5파 후 반전", "S4": "S4 삼각형 돌파",
         "S5": "S5 합의 필터(반익절·본절)"}
WHY = {"SL": "손절", "TP1": "TP1 도달(절반 익절)", "TP2": "TP2 도달(전량 익절)", "BE": "본절 청산",
       "TIME": "30일 보유 만료 청산"}


def _n(x):
    return f"{x:,.0f}" if x is not None else "-"


def _dir(d):
    return "롱" if d > 0 else "숏"


def verdict_of(state, book):
    v = (state.get("verdicts") or {}).get(book)
    if v == "PASS":
        cav = (state.get("verdict_caveats") or {}).get(book)
        return "PASS", "홀드아웃 검증 합격(PASS)" + (f" · 주의: {cav}" if cav else "")
    if v == "FAIL":
        return "FAIL", "홀드아웃 검증 불합격(FAIL) → 모의매매만"
    return None, "홀드아웃 검증 전 → 모의매매만"


def needs_tag(state, book):
    return verdict_of(state, book)[0] != "PASS"


def _wrap(state, book, title, lines, priority=3, tags=None):
    tagged = needs_tag(state, book)
    if tagged:
        title = f"[{TAG}] {title}"
        lines = lines + [f"※ {TAG} — 실제 주문 아님"]
    src = state.get("source")
    if src and not str(src).startswith("binance"):
        lines = lines + [f"데이터: {src}"]
    return dict(title=title, body="\n".join(lines), priority=priority,
                tags=(tags or []) + (["test_tube"] if tagged else []), book=book)


def _ids(state):
    ids = {}
    for b, bk in (state.get("books") or {}).items():
        if bk.get("open"):
            ids[bk["open"]["id"]] = bk["open"]
    return ids


def entry_msg(state, pos):
    risk = abs(pos["entry"] / pos["stop"] - 1) * 100
    lines = [f"방향: {_dir(pos['dir'])} · 셋업: {NAMES.get(pos['book'], pos['book'])}",
             f"진입: {_n(pos['entry'])} ({pos['entry_time'][:16]} UTC, 1시간봉 시가)",
             f"손절: {_n(pos['stop'])} (-{risk:.1f}%)",
             f"TP1: {_n(pos['tp1'])} · TP2: {_n(pos['tp2'])}",
             f"무효화: {_n(pos['invalidation'])}",
             f"1위 카운팅: {pos.get('count_line') or '-'}",
             f"백테스트 판정: {verdict_of(state, pos['book'])[1]}"]
    return _wrap(state, pos["book"], f"{pos['book']} {_dir(pos['dir'])} 진입 · BTC {_n(pos['entry'])}", lines, 4,
                 ["chart_with_upwards_trend" if pos["dir"] > 0 else "chart_with_downwards_trend"])


def exit_msg(state, pos, ev):
    why = WHY.get(ev["type"], ev["type"])
    lines = [f"{NAMES.get(pos['book'], pos['book'])} {_dir(pos['dir'])} · 진입 {_n(pos['entry'])}",
             f"{why}: {_n(ev['price'])} ({ev['time'][:16]} UTC)"]
    if "pnl_pct" in pos:
        lines.append(f"이번 거래 손익(비용 포함, 1배): {pos['pnl_pct']:+.2f}%")
        st = (state.get("stats") or {}).get(pos["book"], {})
        if st.get("trades"):
            lines.append(f"누적({pos['book']}): {st['trades']}건 · 승 {st['wins']} · 합계 {st['sum_pnl_pct']:+.2f}%"
                         + (f" · PF {st['pf']}" if st.get("pf") is not None else ""))
    else:
        lines.append(f"남은 절반: 손절 {_n(pos['stop_now'])}{' (본절)' if pos.get('be') else ''} · TP2 {_n(pos['tp2'])}")
    lines.append(f"백테스트 판정: {verdict_of(state, pos['book'])[1]}")
    prio = 4 if ev["type"] in ("SL", "TP2") else 3
    return _wrap(state, pos["book"], f"{pos['book']} {why} · BTC {_n(ev['price'])}", lines, prio,
                 ["white_check_mark" if ev["type"].startswith("TP") else "x"])


def build_messages(prev_state, new_state):
    prev_state = prev_state or {}
    msgs = []
    prev_open = _ids(prev_state)
    prev_closed = {p["id"] for p in prev_state.get("closed", [])}
    new_open = _ids(new_state)
    # positions opened since the last run (still open, or already closed in a skipped gap)
    fresh_closed = [p for p in new_state.get("closed", []) if p["id"] not in prev_closed]
    for pid, pos in new_open.items():
        if pid not in prev_open:
            msgs.append(entry_msg(new_state, pos))
            for ev in pos["events"]:
                if ev["type"] == "TP1":
                    msgs.append(exit_msg(new_state, pos, ev))
    for pos in fresh_closed:
        if pos["id"] not in prev_open:
            msgs.append(entry_msg(new_state, pos))
        old = prev_open.get(pos["id"], {})
        seen = len(old.get("events", []))
        for ev in pos["events"][seen:]:
            p = pos if ev is pos["events"][-1] else {k: v for k, v in pos.items() if k != "pnl_pct"}
            msgs.append(exit_msg(new_state, p, ev))
    # TP1 on positions that stay open
    for pid, pos in new_open.items():
        if pid in prev_open:
            for ev in pos["events"][len(prev_open[pid]["events"]):]:
                msgs.append(exit_msg(new_state, pos, ev))
    # invalidation of the previous #1 count
    inv_new, inv_old = new_state.get("last_invalidated"), prev_state.get("last_invalidated")
    if inv_new and (not inv_old or inv_new.get("key") != inv_old.get("key")):
        lines = [f"이전 1위 카운팅이 깨졌습니다: {inv_new.get('line', inv_new['key'])}",
                 f"무효화 가격 {_n(inv_new['level'])} 돌파 ({inv_new['time'][:16]} UTC)"]
        msgs.append(_wrap(new_state, "COMBINED", "1위 카운팅 무효화", lines, 3, ["warning"]))
    # change of the #1 count
    t_new, t_old = new_state.get("top"), prev_state.get("top")
    if t_new and t_old and t_new.get("key") != t_old.get("key"):
        lines = [f"새 1위: {t_new.get('line')}", f"이전 1위: {t_old.get('line')}",
                 f"상위 5개 중 상승 {t_new.get('consensus_up')} · 하락 {t_new.get('consensus_down')}"]
        msgs.append(_wrap(new_state, "COMBINED", "1위 카운팅 변경", lines, 2, ["arrows_counterclockwise"]))
    return msgs


def send_ntfy(topic, title, body, priority=3, tags=None):
    """POST one message to ntfy (JSON publish keeps Korean titles intact). topic=None -> env
    NTFY_TOPIC; if still missing, print instead (dry run). Server: env NTFY_SERVER or ntfy.sh."""
    topic = topic or os.environ.get("NTFY_TOPIC")
    if not topic:
        print("[dry-run ntfy]", json.dumps(dict(title=title, message=body, priority=priority, tags=tags or []),
                                            ensure_ascii=False))
        return False
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    r = requests.post(server, json=dict(topic=topic, title=title, message=body, priority=int(priority),
                                        tags=list(tags or [])), timeout=20)
    r.raise_for_status()
    return True
