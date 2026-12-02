"""Nesting of counts across degrees (1w > 1d > 4h > 1h) and multi-degree scenarios.

Vocabulary (per count c at one degree):
  legs  : the pattern's legs (time = open time of the pivot bar, ns; log price); for a live
          count the last leg is still unfolding.
  slot  : the move that is unfolding NOW at that degree -- the live leg of a live count, or the
          post-pattern move (from the last point to now) of a complete count.
  req   : required sub-structure of every leg (':5' / ':3', from patterns_v2), and of the slot:
          the live leg's requirement; after a complete impulse/terminal the post move is a
          correction (':3'); after a complete correction it is unknown (None).

nest_score(parent, child) -- how well the child count (one degree lower) fits INSIDE the
parent's structure. Components (all documented in report/v3_report.md):
  1. mapping  'same'   : the child is the subdivision of one parent leg (start, and end for
                         finished legs, within 20% of the leg's duration). Direction must match
                         (else -8); structure match with the leg's req +10, mismatch -8 (complete)
                         / -4 (live corrective in a :5 slot); live impulse in a :3 slot +3
                         (it can be the a or c of the :3); unknown req +4.
              'inside' : the child lies inside the parent's CURRENT slot. With-trend: impulse +6
                         (+3 in a :3 slot), corrective -3 in a :5 slot / +3 otherwise.
                         Counter-trend (a sub-wave 2/4/b): corrective +6; impulse -6 in a :5
                         slot (the slot probably ended), else 0; depth > 78.6% of the slot -3,
                         > 100% -8.
              'past'   : child entirely inside an OLDER, finished parent leg (describes the past) -6
              'cross'  : child straddles parent leg boundaries (degree mismatch) -8
  2. time proportion (SB-5/SB-6): child mean leg duration / parent mean leg duration
                         > 1.0 -> -5; 1/30 .. 0.7 -> +2
  3. direction agreement: child next_dir == parent next_dir -> +2, else -2
  4. price inside parent's valid range: when both imply the same next direction, the child's
                         invalidation must not lie beyond the parent's -> +2 / -2

Scenario score = sum over degrees of (count score - best count score at that degree)
                 + sum of nest_score over adjacent pairs (1w-1d, 1d-4h, 4h-1h).
"""
from __future__ import annotations

import itertools

import numpy as np

from ..patterns_v2 import CORRECTIVE_COMPLEX, PATTERNS, R3, R5

DEG_ORDER = ("1w", "1d", "4h", "1h")
IMPULSIVE = ("impulse", "terminal")
CORRECTIVE = tuple(CORRECTIVE_COMPLEX) + ("triangle-c", "triangle-e")
STATIC_REQ = {"impulse": [R5, R3, R5, R3, R5], "terminal": [R3] * 5, "zigzag": [R5, R3, R5],
              "flat": [R3, R3, R5], "triangle-c": [R3] * 5, "triangle-e": [R3] * 5, "diametric": [R3] * 7}


def struct_of(kind):
    return R5 if kind in IMPULSIVE else R3


_REQ_CACHE = {}


def _req(c):
    k = id(c)
    hit = _REQ_CACHE.get(k)
    if hit is not None and hit[0] is c:
        return hit[1]
    r = _req_compute(c)
    if len(_REQ_CACHE) > 500000:
        _REQ_CACHE.clear()
    _REQ_CACHE[k] = (c, r)
    return r


def _req_compute(c):
    try:
        r = PATTERNS[c.kind](list(c.logp), list(c.idx), c.live)
        if r is not None and r.get("req"):
            return list(r["req"])
    except Exception:  # pragma: no cover - defensive
        pass
    base = STATIC_REQ.get(c.kind, [R3] * (len(c.idx) - 1))
    return (base + [R3] * 12)[: len(c.idx) - 1]


class SlotInfo:
    __slots__ = ("legs", "slot", "t0", "tend", "dir", "struct", "next_dir", "inv", "mean_leg", "amp", "c")

    def __init__(self, c, times_ns, now_ns):
        self.c = c
        T = [int(times_ns[b]) for b in c.idx]
        P = list(c.logp)
        req = _req(c)
        n = len(P) - 1
        self.legs = []
        for i in range(n):
            d = 1 if P[i + 1] > P[i] else -1
            self.legs.append([T[i], P[i], T[i + 1], P[i + 1], d, req[i] if i < len(req) else None, False])
        if c.live:
            self.legs[-1][6] = True          # the live leg is the slot
            self.legs[-1][2] = max(self.legs[-1][2], now_ns)
            s = self.legs[-1]
            self.slot = (s[0], s[1], now_ns, s[3], s[4], s[5])
        else:
            post_req = R3 if c.kind in IMPULSIVE else None
            self.slot = (T[-1], P[-1], now_ns, P[-1], c.next_dir, post_req)
        self.t0, self.tend = T[0], T[-1]
        self.dir = c.direction
        self.struct = struct_of(c.kind)
        self.next_dir = c.next_dir
        self.inv = c.invalidation
        durs = [max(1, T[i + 1] - T[i]) for i in range(n)]
        self.mean_leg = float(np.mean(durs)) if durs else 1.0
        self.amp = abs(P[-1] - P[0])


def nest_score(P: SlotInfo, C: SlotInfo, detail=False):
    s, why = 0.0, []
    # ---------------------------------------------------------------- 1. mapping
    mapped = None
    cands = P.legs + ([] if P.c.live else [[P.slot[0], P.slot[1], P.slot[2], P.slot[3], P.slot[4], P.slot[5], True]])
    for L in cands:
        ta, pa, tb, pb, d, req, is_slot = L
        dur = max(1, tb - ta)
        tol = 0.2 * dur
        if abs(C.t0 - ta) <= tol and (is_slot or abs(C.tend - tb) <= tol):
            mapped = ("same", L)
            break
    if mapped is None:
        st = P.slot
        tol = 0.2 * max(1, st[2] - st[0])
        if C.t0 >= st[0] - tol and C.tend <= st[2] + tol:
            mapped = ("inside", st)
        else:
            for L in P.legs:
                if not L[6] and C.t0 >= L[0] - 0.2 * (L[2] - L[0]) and C.tend <= L[2] + 0.2 * (L[2] - L[0]):
                    mapped = ("past", L)
                    break
    if mapped is None:
        s -= 8; why.append("cross -8")
    elif mapped[0] == "past":
        s -= 6; why.append("past -6")
    elif mapped[0] == "same":
        L = mapped[1]
        d, req = L[4], L[5]
        if C.dir != d:
            s -= 8; why.append("same/dir-mismatch -8")
        elif req is None:
            s += 4; why.append("same/req? +4")
        elif C.struct == req:
            s += 10; why.append(f"same/:{req} match +10")
        elif C.c.live and C.struct == R5 and req == R3:
            s += 3; why.append("same/live 5 in :3 +3")
        elif C.c.live:
            s -= 4; why.append("same/live :3 in :5 -4")
        else:
            s -= 8; why.append(f"same/:{C.struct} vs :{req} -8")
    else:
        st = P.slot
        sdir, sreq = st[4], st[5]
        if C.dir == sdir:
            if C.struct == R5:
                v = 3 if sreq == R3 else 6
            else:
                v = -3 if sreq == R5 else 3
            s += v; why.append(f"inside/with {v:+}")
        else:
            if C.struct == R3:
                s += 6; why.append("inside/counter :3 +6")
            elif sreq == R5:
                s -= 6; why.append("inside/counter :5 in :5 -6")
            slot_amp = abs(C.c.logp[0] - st[1])
            # depth of the counter move relative to the slot so far (slot start -> child start)
            if slot_amp > 0:
                depth = C.amp / slot_amp
                if depth > 1.0:
                    s -= 8; why.append("depth>100% -8")
                elif depth > 0.786:
                    s -= 3; why.append("depth>78.6% -3")
    # ---------------------------------------------------------------- 2. time proportion
    ratio = C.mean_leg / max(1.0, P.mean_leg)
    if ratio > 1.0:
        s -= 5; why.append("time ratio>1 -5")
    elif 1 / 30 <= ratio <= 0.7:
        s += 2; why.append("time ratio ok +2")
    # ---------------------------------------------------------------- 3. direction agreement
    if C.next_dir == P.next_dir:
        s += 2; why.append("next_dir agree +2")
    else:
        s -= 2; why.append("next_dir differ -2")
    # ---------------------------------------------------------------- 4. price range
    if C.next_dir == P.next_dir:
        if P.next_dir * (C.inv - P.inv) >= -1e-9:
            s += 2; why.append("inv inside parent +2")
        else:
            s -= 2; why.append("inv beyond parent -2")
    return (s, why) if detail else s


def completes_slot(G: SlotInfo, C: SlotInfo, d) -> bool:
    """The lower-degree count C says G's current counter-trend move (against d) is over:
    C is a COMPLETE corrective pattern in direction -d that starts where G's counter move
    starts (G live correction: its first point; G complete: its last point)."""
    if C is None or C.c.live or C.c.kind not in CORRECTIVE or C.dir != -d or C.next_dir != d:
        return False
    st = G.slot
    if st[4] != -d:
        return False
    if G.c.live:
        if G.c.kind not in CORRECTIVE or G.dir != -d:
            return False   # a live impulse against d is not a correction
        t_start, p_start = G.t0, G.c.logp[0]   # the counter move = the whole live correction
    else:
        t_start, p_start = st[0], st[1]          # the post-pattern move of a complete count
    dur = max(1, st[2] - t_start)
    return abs(C.t0 - t_start) <= 0.25 * dur and abs(C.c.logp[0] - p_start) <= 0.25 * max(C.amp, 1e-9)


def votes(chain, d):
    """chain: [SlotInfo or None] in DEG_ORDER. Returns dict deg -> 1/0 (None if no count).
    A degree agrees with trade direction d if its count implies next move d, or if its current
    move is a counter-trend move inside a parent that implies d and the next lower degree shows
    that counter move complete (correction end confirmed one degree down)."""
    out = {}
    for i, g in enumerate(DEG_ORDER):
        G = chain[i]
        if G is None:
            out[g] = None
            continue
        if G.next_dir == d:
            out[g] = 1
            continue
        parent = chain[i - 1] if i > 0 else None
        child = chain[i + 1] if i + 1 < len(chain) else None
        ok = parent is not None and parent.next_dir == d and completes_slot(G, child, d)
        out[g] = 1 if ok else 0
    return out


class Nester:
    """Builds multi-degree scenarios at one moment from per-degree top-K count lists."""

    def __init__(self, times_by_deg):
        self.times = times_by_deg
        self.cache = {}

    def info(self, deg, c, now_ns):
        k = (deg, id(c), now_ns)
        hit = self.cache.get(k)
        if hit is None or hit.c is not c:
            hit = SlotInfo(c, self.times[deg], now_ns)
            if len(self.cache) > 200000:
                self.cache.clear()
            self.cache[k] = hit
        return hit

    def scenarios(self, lists, now_ns, top=5):
        """lists: dict deg -> list of counts (may be empty/None). Returns list of scenarios
        (score, chain[SlotInfo|None], nest_pairs) best first."""
        infos, base = [], []
        for g in DEG_ORDER:
            L = lists.get(g) or []
            if L:
                I = [self.info(g, c, now_ns) for c in L]
                best = max(c.score for c in L)
                infos.append(I)
                base.append(np.array([c.score - best for c in L]))
            else:
                infos.append([None])
                base.append(np.zeros(1))
        dims = [len(x) for x in infos]
        tot = np.zeros(dims)
        for i, b in enumerate(base):
            shp = [1] * 4
            shp[i] = dims[i]
            tot = tot + b.reshape(shp)
        pairs = []
        for i in range(3):
            # nearest present parent above i+1 is i (missing degrees break the chain)
            M = np.zeros((dims[i], dims[i + 1]))
            if infos[i][0] is not None and infos[i + 1][0] is not None:
                for a, P in enumerate(infos[i]):
                    for b, C in enumerate(infos[i + 1]):
                        M[a, b] = nest_score(P, C)
            shp = [1] * 4
            shp[i], shp[i + 1] = dims[i], dims[i + 1]
            tot = tot + M.reshape(shp)
            pairs.append(M)
        flat = np.argsort(-tot, axis=None, kind="stable")[:top]
        out = []
        for f in flat:
            ix = np.unravel_index(f, dims)
            chain = [infos[g][ix[g]] for g in range(4)]
            nest = [float(pairs[i][ix[i], ix[i + 1]]) for i in range(3)]
            out.append(dict(score=float(tot[ix]), chain=chain, nest=nest, ix=tuple(int(x) for x in ix)))
        return out


def all_combos(n_lists):
    return list(itertools.product(*[range(n) for n in n_lists]))
