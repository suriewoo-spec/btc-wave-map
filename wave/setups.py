"""Turn ranked counts into a small fixed set of trade setups (S1-S4; S5 = consensus filter).

Every setup carries: direction, trigger (price level or sloped line on log price vs 4h-bar
time), stop (= count invalidation, capped at max_stop), TP1, TP2, a deadline and a key so the
same structure is never traded twice.
"""
from __future__ import annotations

import math

FIB = 0.04


def _cap_stop(entry_ref, stop, d, max_stop):
    dist = d * (entry_ref - stop) / entry_ref
    if dist > max_stop:
        return entry_ref * (1 - d * max_stop)
    return stop


def setups_from_counts(counts, k4, dtrend, cfg):
    """counts: top-K list at 4h bar k4 (closed). dtrend: higher-degree trend (+1/-1/0).
    Returns list of dicts (at most one per setup type: the best-ranked qualifying count)."""
    out = {}
    if not counts:
        return []
    for rank, c in enumerate(counts):
        p, ix, d = c.logp, c.idx, c.direction
        # ---------------- S1: waves 1-2 done, wave 3 unfolding ----------------
        if "S1" not in out and c.kind == "impulse" and c.live and len(p) == 4:
            w1 = p[1] - p[0]
            r2 = abs(p[2] - p[1]) / abs(w1)
            if 0.382 * (1 - FIB) <= r2 <= 0.786 * (1 + FIB):
                out["S1"] = dict(setup="S1", dir=d, trig="pivot", stop=math.exp(p[0]),
                                 tp1=math.exp(p[2] + 1.0 * w1), tp2=math.exp(p[2] + 1.618 * w1),
                                 deadline=None, key=("S1",) + tuple(ix[:3]), rank=rank, count=c)
        # ---------------- S2: completed correction against the higher-degree trend --------
        if ("S2" not in out and c.kind in cfg.get("corr_kinds", ("zigzag", "flat", "double")) and not c.live
                and c.prior is not None
                and dtrend == -d):
            I = p[0] - c.prior[1]  # signed prior impulse (direction -d)
            corr = abs(p[-1] - p[0])
            if I * d < 0 and abs(I) > 0 and 0.236 <= corr / abs(I) < 1.0:
                td = -d
                out["S2"] = dict(setup="S2", dir=td, trig="pivot", stop=math.exp(p[-1]),
                                 tp1=math.exp(p[-1] + 0.618 * I), tp2=math.exp(p[-1] + 1.0 * I),
                                 deadline=None, key=("S2",) + tuple(ix), rank=rank, count=c)
        # ---------------- S3: completed impulse + 2-4 line break (CONF-IMP stage 1) -------
        if "S3" not in out and c.kind == "impulse" and not c.live and len(p) == 6:
            whole = p[5] - p[0]
            T5 = ix[5] - ix[4]
            out["S3"] = dict(setup="S3", dir=-d, trig="line", line=((ix[2], p[2]), (ix[4], p[4])),
                             stop=math.exp(p[5]), tp1=math.exp(p[5] - 0.382 * whole),
                             tp2=math.exp(p[5] - 0.618 * whole), deadline=ix[5] + T5,
                             key=("S3",) + tuple(ix), rank=rank, count=c)
        # ---------------- S4: completed triangle, thrust after b-d line break -------------
        if "S4" not in out and c.kind in ("triangle-c", "triangle-e") and not c.live:
            e_dir = 1 if p[5] > p[4] else -1
            td = -e_dir
            Ls = [abs(p[i + 1] - p[i]) for i in range(5)]
            if c.kind == "triangle-c":
                tp1, tp2 = p[5] + td * 0.618 * max(Ls), p[5] + td * max(Ls)
            else:
                tp1, tp2 = p[5] + td * 0.382 * Ls[4], p[5] + td * 0.5 * Ls[4]
            Te = ix[5] - ix[4]
            out["S4"] = dict(setup="S4", dir=td, trig="line", line=((ix[2], p[2]), (ix[4], p[4])),
                             stop=math.exp(p[5]), tp1=math.exp(tp1), tp2=math.exp(tp2),
                             deadline=ix[5] + Te, key=("S4",) + tuple(ix), rank=rank, count=c)
    res = []
    for s in out.values():
        s["k4"] = k4
        s["consensus"] = sum(1 for c in counts if c.next_dir == s["dir"])
        res.append(s)
    return res


def line_value(line, x):
    (x0, y0), (x1, y1) = line
    if x1 == x0:
        return y1
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
