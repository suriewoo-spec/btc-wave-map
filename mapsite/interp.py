"""Group ranked counts into distinct interpretations ("해석").

Counts that share the same pivots after their starting point (e.g. the same A-B-C-D-E with a
different 0, or the same pivots found at two zigzag sensitivities) are one interpretation.
Key = (family, complete?, times of points[1:]); for an unfinished pattern the running extreme
(last point) moves every bar, so it is left out of the key -> ids stay stable between runs.
"""
from __future__ import annotations

import hashlib
import math

import pandas as pd

from . import explain as X

KST = "Asia/Seoul"


def _ts(times, b) -> pd.Timestamp:
    t = pd.Timestamp(times[int(b)])
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def group_key(c, times) -> tuple:
    pts = list(c.idx[1:-1] if c.live else c.idx[1:])
    return (c.kind, bool(c.live), tuple(str(_ts(times, b)) for b in pts))


def interp_id(key: tuple) -> str:
    return hashlib.sha1(repr(key).encode()).hexdigest()[:10]


def group_counts(counts, times) -> list[list]:
    """counts: ranked Count list (best first). Returns groups (lists of Count), ordered by the
    best score in each group, then group size (more supporting counts first)."""
    groups: dict[tuple, list] = {}
    order = []
    for c in counts:
        k = group_key(c, times)
        if k not in groups:
            groups[k] = []
            order.append(k)
        groups[k].append(c)
    out = [(k, sorted(groups[k], key=lambda c: -c.score)) for k in order]
    out.sort(key=lambda kv: (-kv[1][0].score, -len(kv[1])))
    return out


def _fmt_time(t: pd.Timestamp, tf: str) -> str:
    k = t.tz_convert(KST)
    return k.strftime("%Y-%m-%d") if tf in ("w", "d") else k.strftime("%Y-%m-%d %H:%M")


MAX_TARGET_DIST = 0.70


def is_unrealistic(target: float, price: float) -> bool:
    """Safety net: a target more than 70% away from the current price is shown greyed as
    '비현실적 목표(참고 제외)' and never used as the primary target (summary, notifications, grading)."""
    return abs(target / price - 1) > MAX_TARGET_DIST


def primary_target(targets: list[dict], next_dir: int, price: float):
    """First target lying in the expected direction from the current price; else None."""
    ahead = [t for t in targets if next_dir * (t["price"] - price) > 0 and not t.get("unrealistic")]
    if not ahead:
        return None
    return min(ahead, key=lambda t: abs(t["price"] - price))


def describe(key, members, times, tf: str, price: float, rank: int) -> dict:
    c = members[0]
    ko, en = X.pattern_names(c.sub)
    labels = c.labels
    prices = [math.exp(v) for v in c.logp]
    points = []
    for lab, b, p in zip(labels, c.idx, prices):
        t = _ts(times, b)
        points.append(dict(label=lab, t=int(t.timestamp()), time_kst=_fmt_time(t, tf), price=round(p, 1)))
    targets = [dict(name=n, price=round(math.exp(v), 1), method=X.target_method(n),
                    unrealistic=is_unrealistic(math.exp(v), price)) for n, v in c.targets]
    inv = round(math.exp(c.invalidation), 1)
    tgt = primary_target(targets, c.next_dir, price)
    alts = []
    for m in members[1:]:
        t0 = _ts(times, m.idx[0])
        alts.append(dict(time_kst=_fmt_time(t0, tf), price=round(math.exp(m.logp[0]), 1),
                         score=round(m.score, 1), level=int(m.level)))
    n_legs = len(c.idx) - 1
    inv_broken = (c.next_dir * (price - inv) < 0) if not c.live else False
    return dict(
        id=interp_id(key), rank=rank, family=c.kind, family_ko=X.FAMILY_KO.get(c.kind, c.kind),
        pattern=c.sub, name_ko=ko, name_en=en, complete=not c.live, score=round(c.score, 1),
        level=int(c.level), next_dir=int(c.next_dir), view=X.view_label(c.next_dir),
        points=points, ratios=X.leg_ratios(labels, prices),
        rules=X.rules_satisfied(c.kind, n_legs, c.live),
        target=tgt, targets=targets,
        invalidation=dict(price=inv, meaning=X.invalidation_meaning(not c.live, labels[-1], inv, price),
                          broken_now=bool(inv_broken)),
        penalties=[dict(raw=n, ko=X.translate_note(n)) for n in c.notes],
        n_counts=len(members), alt_starts=alts,
    )


def interpretations(counts, times, tf: str, price: float, max_n: int = 4):
    """-> (list of interpretation dicts, list of representative Count objects)."""
    out, reps = [], []
    for i, (k, members) in enumerate(group_counts(counts, times)[:max_n]):
        out.append(describe(k, members, times, tf, price, i + 1))
        reps.append(members[0])
    return out, reps
