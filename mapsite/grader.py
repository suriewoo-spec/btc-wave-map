"""채점 기록: append-only log of each run's #1 interpretation per timeframe, and a grader that
checks, with prices AFTER the record time, whether the target or the invalidation was touched
first.

history.jsonl line: {"asof_utc", "price", "tops": {tf: {id, family, pattern, name_ko, next_dir,
target, invalidation, score}}}. A "prediction" starts the first time an interpretation id
becomes #1 on a timeframe; repeated runs with the same #1 do not create new predictions.
Grading uses 1h bars (4h bars before the 1h data starts). If one bar touches both levels the
result is counted as invalidation first (conservative; the order inside a bar is unknown).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

TFS = ("w", "d", "4h", "1h")


def read_history(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def history_entry(data: dict) -> dict:
    tops = {}
    for tf in TFS:
        it = (data["timeframes"].get(tf) or {}).get("interpretations") or []
        if not it:
            continue
        a = it[0]
        tops[tf] = dict(id=a["id"], family=a["family"], pattern=a["pattern"], name_ko=a["name_ko"],
                        next_dir=a["next_dir"], target=(a["target"] or {}).get("price"),
                        invalidation=a["invalidation"]["price"], score=a["score"])
    return dict(asof_utc=data["asof_utc"], price=data["price"], tops=tops)


def append_history(path: Path, entry: dict) -> bool:
    """Append unless the last line has the same asof (re-run of the same bar). Returns True if written."""
    hist = read_history(path)
    if hist and hist[-1].get("asof_utc") == entry["asof_utc"]:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return True


def predictions(history: list[dict]) -> list[dict]:
    out, last = [], {}
    for h in history:
        for tf, top in (h.get("tops") or {}).items():
            if last.get(tf) == top["id"]:
                continue
            last[tf] = top["id"]
            out.append(dict(tf=tf, start_utc=h["asof_utc"], price=h["price"], **top))
    return out


def grade_one(pred: dict, bars: pd.DataFrame) -> dict:
    """bars: OHLC indexed by bar OPEN time (UTC) with a 'close_time' column or a fixed step.
    Only bars that open at/after the record time are used."""
    start = pd.Timestamp(pred["start_utc"])
    if start.tzinfo is None:
        start = start.tz_localize("UTC")
    res = dict(pred, outcome="open", outcome_time=None)
    tgt, inv, p0 = pred.get("target"), pred.get("invalidation"), pred["price"]
    if tgt is None:
        res["outcome"] = "no_target"
        return res
    after = bars[bars.index >= start]
    t_up, i_up = tgt > p0, inv > p0
    for ts, row in after.iterrows():
        hit_t = row["high"] >= tgt if t_up else row["low"] <= tgt
        hit_i = row["high"] >= inv if i_up else row["low"] <= inv
        if hit_i:
            res.update(outcome="invalid", outcome_time=str(ts))
            return res
        if hit_t:
            res.update(outcome="target", outcome_time=str(ts))
            return res
    return res


def grading_bars(h1: pd.DataFrame, h4: pd.DataFrame) -> pd.DataFrame:
    old = h4[h4.index < h1.index[0]] if len(h1) else h4
    return pd.concat([old[["high", "low"]], h1[["high", "low"]]]).sort_index()


def _table(rows, key):
    agg = {}
    for r in rows:
        k = r[key]
        a = agg.setdefault(k, dict(key=k, n=0, target=0, invalid=0, open=0, no_target=0))
        a["n"] += 1
        a[r["outcome"]] += 1
    out = []
    for a in agg.values():
        decided = a["target"] + a["invalid"]
        a["hit_rate"] = round(a["target"] / decided * 100, 1) if decided else None
        out.append(a)
    return sorted(out, key=lambda a: -a["n"])


def grade(history: list[dict], bars: pd.DataFrame) -> dict:
    graded = [grade_one(p, bars) for p in predictions(history)]
    return dict(
        n_runs=len(history), first_run=history[0]["asof_utc"] if history else None,
        predictions=graded[-40:][::-1],
        by_tf=_table(graded, "tf"), by_pattern=_table(graded, "family"),
        rule="1시간봉 고가·저가로 목표가와 무효화 가격 중 먼저 닿은 쪽을 셉니다. 한 봉에서 둘 다 닿으면 무효화로 셉니다(보수적).",
    )
