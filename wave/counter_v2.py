"""Count enumeration and ranking, engine v2.

Same enumeration as v1 (wave/counter.py) plus:
  * patterns_v2 registry (wave-2 rule restored, combination-with-triangle, triple, diametric);
  * sub-wave structure validation of every finished leg against the next finer zigzag level
    (wave/structure.py): hard reject on a decisive contradiction, penalty otherwise.

Zigzag stack for v2: base x (0.55, 1.0, 1.8, 3.2). Counts are built on the upper three
levels (numbered 0..2 as in v1); level i uses zigzag i+1 for its legs and zigzag i for the
sub-structure of those legs.
"""
from __future__ import annotations

import math

from . import counter as v1c
from .counter import Count, _annotate, _paths_ending, _valid_matrix
from .patterns_v2 import COMPLETE_BY_LEGS, CORRECTIVE_COMPLEX, LIVE_BY_LEGS, PATTERNS
from .structure import StructureOracle, check_structure

V2_LEVEL_MULTS = (0.55, 1.0, 1.8, 3.2)

v1c.LABELS.update({
    "comb-tri": ["0", "W-a", "W-b", "W", "X", "a", "b", "c", "d", "e"],
    "triple": ["0", "W-a", "W-b", "W", "X1", "Y-a", "Y-b", "Y", "X2", "Z-a", "Z-b", "Z"],
    "diametric": ["0", "a", "b", "c", "d", "e", "f", "g"],
})


def mults_v2(base):
    return tuple(round(base * m, 3) for m in V2_LEVEL_MULTS)


def _annotate_v2(c: Count):
    if c.kind in ("comb-tri", "triple", "diametric"):
        p, d = c.logp, c.direction
        c.next_dir = -d
        last = p[-1]
        c.invalidation = last
        whole = p[-1] - p[0]
        if c.kind == "diametric":
            c.next_dir = -(1 if p[-1] > p[-2] else -1)  # move after g reverses g (DIA-5)
            c.targets = [("g start", p[-2]), ("pattern start", p[0])]
        else:
            c.targets = [("61.8% retr", last - 0.618 * whole), ("pattern start", p[0])]
        return
    _annotate(c)


def enumerate_counts_v2(piv_idx, piv_price, piv_type, live, oracle, t, level=0, N=11):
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
            tt = [idx[i] for i in path]
            for kind in table[nl]:
                r = PATTERNS[kind](p, tt, is_live)
                if r is None:
                    continue
                ok, spen, snotes = check_structure(r["req"], tt, p, is_live, oracle, t)
                if not ok:
                    continue
                score = 100 - r["pen"] - spen + r["bonus"] + 1.5 * nl - (6 if is_live else 0)
                c = Count(kind, r["sub"], level, tt, p, is_live, score, 1 if p[1] > p[0] else -1,
                          notes=r["notes"] + snotes)
                if not is_live and kind in CORRECTIVE_COMPLEX:
                    j0 = path[0]
                    cands = [q for q in range(j0) if V[q][j0]]
                    if cands:
                        q = max(cands, key=lambda q: abs(price[q] - price[j0]))
                        c.prior = (idx[q], price[q])
                _annotate_v2(c)
                out.append(c)
    return out


class CounterV2:
    """Holds the 4-level zigzag stack and one structure oracle per count level."""

    def __init__(self, zzs4):
        assert len(zzs4) == 4
        self.zzs = zzs4
        self.oracles = [StructureOracle(zzs4[i], zzs4[i + 1]) for i in range(3)]

    def top_counts(self, t, N=11, K=5):
        allc = []
        for lev in range(3):
            z = self.zzs[lev + 1]
            nk = int(z.n_known[t])
            if nk < 3:
                continue
            live = (int(z.live_idx[t]), float(z.live_price[t]), int(z.live_type[t]))
            allc.extend(enumerate_counts_v2(z.piv_idx[:nk], z.piv_price[:nk], z.piv_type[:nk], live,
                                            self.oracles[lev], t, lev, N))
        best = {}
        for c in allc:
            k = (c.kind, c.sub, tuple(c.idx), c.live)
            if k not in best or c.score > best[k].score:
                best[k] = c
        ranked = sorted(best.values(), key=lambda c: (-c.score, -len(c.idx), c.level, tuple(c.idx)))
        return ranked[:K], ranked


def counter_for(df, base):
    from .zigzag import multi_zigzag
    return CounterV2(multi_zigzag(df, mults_v2(base)))
