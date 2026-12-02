"""Count enumeration and ranking.

For one zigzag sensitivity and one time t we take the last N confirmed pivots plus the
live (unconfirmed) extreme L. A *path* is an alternating subsequence of those points in
which every leg's endpoints are the extremes of all points between them (a monowave
group, MW-10/AMB-4). Paths end either at the last confirmed pivot (pattern complete,
the live leg is the post-pattern move) or at L (last wave still unfolding: in-progress
pattern, the source of forward setups). Each path is tested against every pattern that
fits its leg count; survivors are scored (100 - penalties + guideline bonus) and the
top-K over all sensitivities are returned.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .patterns import COMPLETE_BY_LEGS, LIVE_BY_LEGS, PATTERNS

LABELS = {
    "impulse": ["0", "1", "2", "3", "4", "5"],
    "terminal": ["0", "1", "2", "3", "4", "5"],
    "zigzag": ["0", "A", "B", "C"],
    "flat": ["0", "A", "B", "C"],
    "triangle-c": ["0", "A", "B", "C", "D", "E"],
    "triangle-e": ["0", "A", "B", "C", "D", "E"],
    "double": ["0", "W-a", "W-b", "W", "X", "Y-a", "Y-b", "Y"],
}


@dataclass
class Count:
    kind: str                 # pattern family
    sub: str                  # variant
    level: int                # sensitivity index (0 = finest)
    idx: list                 # bar indices of the points
    logp: list                # log prices of the points
    live: bool                # last point is an unfinished leg
    score: float
    direction: int            # direction of the pattern's first leg (+1 up)
    next_dir: int = 0         # implied direction of the next expected move from now
    invalidation: float = 0.0  # log price
    targets: list = field(default_factory=list)  # [(name, logprice)]
    notes: list = field(default_factory=list)
    prior: tuple = None       # (bar idx, log price) start of the prior impulse (complete corrections)

    @property
    def key(self):
        return (self.kind, tuple(self.idx[:-1]) if self.live else tuple(self.idx), self.live)

    @property
    def labels(self):
        lab = LABELS[self.kind][: len(self.idx)]
        if self.live:
            lab = lab[:-1] + [lab[-1] + "?"]
        return lab

    def to_dict(self, times=None):
        f = math.exp
        pts = []
        for i, (b, lp) in enumerate(zip(self.idx, self.logp)):
            pts.append({"label": self.labels[i], "bar": int(b),
                        "time": str(times[b]) if times is not None else None, "price": round(f(lp), 2)})
        return {"pattern": self.sub, "family": self.kind, "level": self.level, "complete": not self.live,
                "score": round(self.score, 2), "direction": "up" if self.direction > 0 else "down",
                "next_dir": "up" if self.next_dir > 0 else "down",
                "invalidation": round(f(self.invalidation), 2),
                "targets": [{"name": n, "price": round(f(v), 2)} for n, v in self.targets],
                "points": pts, "notes": self.notes}


def _valid_matrix(price, typ):
    n = len(price)
    V = [[False] * n for _ in range(n)]
    for a in range(n):
        lo_seen, hi_seen = math.inf, -math.inf
        for b in range(a + 1, n):
            if typ[a] != typ[b]:
                if typ[a] < 0:  # leg up: a is min, b is max of the span
                    ok = price[a] <= lo_seen and price[b] >= hi_seen and price[b] > price[a]
                else:
                    ok = price[a] >= hi_seen and price[b] <= lo_seen and price[b] < price[a]
                V[a][b] = ok
            lo_seen = min(lo_seen, price[b])
            hi_seen = max(hi_seen, price[b])
    return V


def _paths_ending(V, end, legs_set):
    """All paths (index lists) ending at `end` with number of legs in legs_set."""
    maxl = max(legs_set)
    out = []
    # backward DFS from end
    stack = [[end]]
    while stack:
        path = stack.pop()
        nl = len(path) - 1
        if nl in legs_set:
            out.append(path[::-1])
        if nl >= maxl:
            continue
        head = path[-1]
        for a in range(head - 1, -1, -1):
            if V[a][head]:
                stack.append(path + [a])
    return out


def _annotate(c: Count):
    """implied next direction, invalidation and Fibonacci target zones (log prices)."""
    p, d = c.logp, c.direction
    k = c.kind
    leg = lambda i: p[i + 1] - p[i]  # signed
    T = []
    if not c.live:
        c.next_dir = -d  # finished pattern => reversal of its net direction
        last = p[-1]
        c.invalidation = last  # pattern end exceeded => pattern not complete
        whole = p[-1] - p[0]
        if k == "impulse":
            T = [("38.2% retr", last - 0.382 * whole), ("61.8% retr", last - 0.618 * whole), ("w4 end", p[4])]
        elif k == "terminal":
            T = [("50% retr", last - 0.5 * whole), ("terminal start", p[0])]
        elif k in ("zigzag", "flat", "double"):
            T = [("61.8% retr", last - 0.618 * whole), ("pattern start", p[0])]
        elif k.startswith("triangle"):
            e_dir = 1 if leg(4) > 0 else -1
            c.next_dir = -e_dir
            widest = max(abs(leg(i)) for i in range(5))
            if k == "triangle-c":
                T = [("0.618 widest", last - e_dir * 0.618 * widest), ("1.0 widest", last - e_dir * widest)]
            else:
                T = [("0.382 e", last - e_dir * 0.382 * abs(leg(4))), ("0.5 e", last - e_dir * 0.5 * abs(leg(4)))]
    else:
        live_dir = 1 if leg(len(p) - 2) > 0 else -1
        c.next_dir = live_dir
        n = len(p) - 1
        if k == "impulse":
            if n == 3:  # wave 3 unfolding
                c.invalidation = p[0]
                T = [("w3=1.0 w1", p[2] + leg(0)), ("w3=1.618 w1", p[2] + 1.618 * leg(0)),
                     ("w3=2.618 w1", p[2] + 2.618 * leg(0))]
            elif n == 4:  # wave 4 unfolding: expect w4 zone then w5
                c.invalidation = p[1]
                r4 = abs(p[4] - p[3]) / abs(leg(2))
                c.next_dir = -d if r4 < 0.236 else d
                T = [("w4 38.2%", p[3] - 0.382 * leg(2)), ("w5=w1", p[3] - 0.382 * leg(2) + leg(0))]
            else:  # wave 5 unfolding
                c.invalidation = p[4]
                T = [("w5=0.618 w1", p[4] + 0.618 * leg(0)), ("w5=w1", p[4] + leg(0)),
                     ("w5=0.618 w1-3", p[4] + 0.618 * (p[3] - p[0]))]
        elif k == "terminal":
            c.invalidation = p[4]
            T = [("w5=0.618 w3", p[4] + 0.618 * leg(2)), ("w5=w3", p[4] + 0.99 * leg(2))]
        elif k in ("zigzag", "flat"):
            c.invalidation = p[2]
            T = [("c=0.618a", p[2] + 0.618 * leg(0)), ("c=a", p[2] + leg(0)), ("c=1.618a", p[2] + 1.618 * leg(0))]
        elif k == "double":
            c.invalidation = p[6]
            T = [("Y=0.618W", p[6] + 0.618 * (p[3] - p[0])), ("Y=W", p[6] + (p[3] - p[0]))]
        elif k.startswith("triangle"):
            c.invalidation = p[3]
            T = [("e=0.618c", p[4] + 0.618 * leg(2))]
    c.targets = T


def enumerate_counts(piv_idx, piv_price, piv_type, live, level=0, N=11, max_legs=7):
    """piv_*: confirmed pivots (time ordered); live = (idx, price, type) or None."""
    m = len(piv_idx)
    s = max(0, m - N)
    idx = list(piv_idx[s:]); price = list(piv_price[s:]); typ = list(piv_type[s:])
    has_live = live is not None and len(idx) > 0 and live[2] != typ[-1] and live[0] > idx[-1]
    if has_live:
        idx.append(int(live[0])); price.append(float(live[1])); typ.append(int(live[2]))
    if len(idx) < 4:
        return []
    V = _valid_matrix(price, typ)
    out = []
    last_conf = len(idx) - 1 - (1 if has_live else 0)
    jobs = [(last_conf, COMPLETE_BY_LEGS, False)]
    if has_live:
        jobs.append((len(idx) - 1, LIVE_BY_LEGS, True))
    for end, table, is_live in jobs:
        for path in _paths_ending(V, end, set(table)):
            nl = len(path) - 1
            p = [price[i] for i in path]
            t = [idx[i] for i in path]
            for kind in table[nl]:
                r = PATTERNS[kind](p, t, is_live)
                if r is None:
                    continue
                # mild preference for larger, more complete structures
                score = 100 - r["pen"] + r["bonus"] + 1.5 * nl - (6 if is_live else 0)
                c = Count(kind, r["sub"], level, t, p, is_live, score, 1 if p[1] > p[0] else -1, notes=r["notes"])
                if not is_live and kind in ("zigzag", "flat", "double"):
                    # prior impulse = largest monowave group ending at the correction's start
                    j0 = path[0]
                    cands = [q for q in range(j0) if V[q][j0]]
                    if cands:
                        q = max(cands, key=lambda q: abs(price[q] - price[j0]))
                        c.prior = (idx[q], price[q])
                _annotate(c)
                out.append(c)
    return out


def top_counts(zzs, t, N=11, K=5, levels=None):
    """Counts as known at bar t (close of bar t) across all sensitivities. Returns top-K."""
    allc = []
    for lev, z in enumerate(zzs):
        if levels is not None and lev not in levels:
            continue
        nk = int(z.n_known[t])
        if nk < 3:
            continue
        live = (int(z.live_idx[t]), float(z.live_price[t]), int(z.live_type[t]))
        allc.extend(enumerate_counts(z.piv_idx[:nk], z.piv_price[:nk], z.piv_type[:nk], live, lev, N))
    best = {}
    for c in allc:
        k = (c.kind, c.sub, tuple(c.idx), c.live)
        if k not in best or c.score > best[k].score:
            best[k] = c
    ranked = sorted(best.values(), key=lambda c: (-c.score, -len(c.idx), c.level, tuple(c.idx)))
    return ranked[:K], ranked
