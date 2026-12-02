"""Sub-wave structure (':5' vs ':3') of a leg, read from the next finer zigzag degree.

For a leg A->B of a count at zigzag level L we take the confirmed pivots of level L-1 (the
finer, more sensitive zigzag) that lie strictly inside (A, B) and were already known at the
evaluation bar (causal), rebuild an alternating sequence A, ..., B and ask which standard
patterns can explain it (CMP-2 compaction targets):
    impulse / terminal (5 legs)                -> ':5'
    zigzag, flat (3), triangle (5), double / diametric (7) -> ':3'
Paths may skip inner pivots (monowave groups, MW-10), so a 7-pivot leg can still read as a
3-leg zigzag. Only one degree down is examined (no recursion).

Decision (documented in report/v2_report.md):
    decisive '5' : >= 5 sub-legs, an impulse/terminal fits, no correction fits
    decisive '3' : >= 5 sub-legs, a correction fits, no impulse/terminal fits; or exactly 3
                   sub-legs that fit a zigzag/flat with the middle leg retracing > 61.8%(+tol)
                   (a trending impulse with a hidden wave cannot have such a deep wave 2, IMP-2)
    lean         : 3 shallow sub-legs (zigzag OR impulse with an unseen 4th) -> lean '5' if the
                   last sub-leg >= 161.8% of the first (extended 3rd likely), else lean '3';
                   >= 3 sub-legs that fit nothing -> lean '3' (non-standard = complex correction)
    ambiguous    : a single monowave (no sub-structure visible at this degree), or both fit.
                   For monowaves the Retracement-Rule base label (RR-0.1, rules 1-7, from the
                   next leg of the pattern) is used as a weak hint.
The counter REJECTS a count when a leg's decisive structure contradicts the pattern's
requirement, PENALISES it heavily when the lean contradicts it, and lightly when ambiguous.
"""
from __future__ import annotations

import numpy as np

from .counter import _valid_matrix
from .patterns import hi
from .patterns_v2 import PATTERNS, R3, R5, SUB_FITS

MAX_SUB_POINTS = 14  # more inner pivots than this -> treat as 'complex' (too detailed)


def rr_rule(m1: float, m2: float) -> int:
    """Neely Retracement Rule number from r = m2/m1 (RR-0.1), +-4% tolerance at 61.8%."""
    r = m2 / m1
    if r < 0.382:
        return 1
    if r < 0.618 * 0.96:
        return 2
    if r <= 0.618 * 1.04:
        return 3
    if r < 1.0:
        return 4
    if r < 1.618:
        return 5
    if r <= 2.618:
        return 6
    return 7


def rr_base_labels(rule: int, ends_pattern: bool) -> set:
    """Coarse base Structure List per rule (RR1..RR7). Rules 1-2 -> ':5' base; rule 3 -> both;
    rule 4 -> ':F3/:c3' (+ :s5); rules 5-7 -> ':3' or ':L5' (a five only when it ENDS a pattern)."""
    if rule in (1, 2):
        return {R5}
    if rule == 3:
        return {R5, R3}
    if rule == 4:
        return {R3}
    return {R3, R5} if ends_pattern else {R3}


def _forward_paths(V, n, legs_set):
    """Paths 0 -> n-1 through V with a leg count in legs_set."""
    maxl = max(legs_set)
    out, stack = [], [[0]]
    while stack:
        path = stack.pop()
        head = path[-1]
        nl = len(path) - 1
        if head == n - 1:
            if nl in legs_set:
                out.append(path)
            continue
        if nl >= maxl:
            continue
        for b in range(head + 1, n):
            if V[head][b]:
                stack.append(path + [b])
    return out


def classify_points(idx, logp):
    """idx/logp: alternating points from leg start to leg end (inclusive)."""
    k = len(idx) - 1
    if k <= 1:
        return dict(k=k, kind="mono", has5=False, has3=False, decisive=None, lean=None)
    if k + 1 > MAX_SUB_POINTS:
        return dict(k=k, kind="complex", has5=False, has3=False, decisive=None, lean=None)
    up = logp[-1] > logp[0]
    typ = [(-1 if up else 1) if i % 2 == 0 else (1 if up else -1) for i in range(len(idx))]
    V = _valid_matrix(list(logp), typ)
    fits = []
    for path in _forward_paths(V, len(idx), set(SUB_FITS)):
        nl = len(path) - 1
        p = [logp[i] for i in path]
        t = [idx[i] for i in path]
        for kind, lab in SUB_FITS[nl]:
            if PATTERNS[kind](p, t, False) is not None:
                fits.append((kind, nl, lab, tuple(path)))
    # read the finest consistent decomposition: only fits that use the most legs count
    # (grouping visible sub-waves into fewer legs is how 5 visible waves would otherwise
    # also 'fit' a truncated zigzag; Neely groups only smaller-degree waves, MW-10)
    nl_star = max((f[1] for f in fits), default=0)
    top = [f for f in fits if f[1] == nl_star]
    has5 = any(f[2] == R5 for f in top)
    has3 = any(f[2] == R3 for f in top)
    decisive = lean = None
    if not fits:
        lean = R3  # nothing standard fits -> non-standard / complex correction
    elif nl_star >= 5:
        if has5 and not has3:
            decisive = R5
        elif has3 and not has5:
            decisive = R3
    else:  # best reading has 3 legs: zigzag/flat, or an impulse with a sub-wave not visible
        path = top[0][3]
        a, b, c = (abs(logp[path[i + 1]] - logp[path[i]]) for i in range(3))
        if b / a > hi(0.618):
            decisive = R3
        else:
            lean = R5 if c >= 1.618 * a * 0.96 else R3
    fits = [(f[0], f[1]) for f in fits]
    kind = "both" if (has5 and has3) else ("fit5" if has5 else ("fit3" if has3 else "nofit"))
    return dict(k=k, kind=kind, has5=has5, has3=has3, decisive=decisive, lean=lean, fits=fits)


class StructureOracle:
    """Memoised leg classifier. Causal: pivots used must be known at t.

    zz_list = [finer zigzag, the count's own zigzag]. The finer degree is used first; if a
    leg holds too many finer pivots (it is a monowave GROUP spanning several pivots of the
    count's own degree, MW-10), the count's own-degree pivots inside the leg are used."""

    def __init__(self, sub_zz, own_zz=None):
        self.zs = [z for z in (sub_zz, own_zz) if z is not None]
        self.memo = {}

    @property
    def z(self):
        return self.zs[0]

    def inner_points(self, a, b, t, z=None):
        z = z or self.zs[0]
        lo_ = int(np.searchsorted(z.piv_idx, a, side="right"))
        hi_ = int(np.searchsorted(z.piv_idx, b, side="left"))
        return [q for q in range(lo_, hi_) if z.piv_known[q] <= t]

    def leg(self, a, pa, b, pb, t):
        sel = self.inner_points(a, b, t)
        zi = 0
        if len(sel) + 2 > MAX_SUB_POINTS and len(self.zs) > 1:
            zi, sel = 1, self.inner_points(a, b, t, self.zs[1])
        key = (zi, a, b, tuple(sel))
        hit = self.memo.get(key)
        if hit is not None:
            return hit
        z = self.zs[zi]
        up = pb > pa
        # alternating rebuild: start A, inner pivots, end B; same-type runs keep the extreme
        pts = [(a, pa, -1 if up else 1)]
        for q in sel:
            i, pr, ty = int(z.piv_idx[q]), float(z.piv_price[q]), int(z.piv_type[q])
            # outside the leg's range -> not part of this leg (should not happen)
            if (up and (pr > pb or pr < pa)) or (not up and (pr < pb or pr > pa)):
                continue
            if ty == pts[-1][2]:
                if len(pts) > 1 and ((ty > 0 and pr > pts[-1][1]) or (ty < 0 and pr < pts[-1][1])):
                    pts[-1] = (i, pr, ty)
                continue
            pts.append((i, pr, ty))
        end_ty = 1 if up else -1
        if pts[-1][2] == end_ty:
            if len(pts) > 1:
                pts.pop()
        pts.append((b, pb, end_ty))
        if len(pts) % 2 == 1:  # must be an odd number of legs -> even number of points
            pts = [pts[0], pts[-1]]
        res = classify_points([x[0] for x in pts], [x[1] for x in pts])
        self.memo[key] = res
        return res


AMB_PEN = 1.5    # ambiguous (monowave / both fit): light
RR_PEN = 3.0     # monowave whose Retracement-Rule base label contradicts the requirement
LEAN_PEN = 12.0  # sub-structure leans against the requirement: heavy


def check_structure(req, idx, logp, live, oracle: StructureOracle, t):
    """Return (ok, penalty, notes). ok=False -> hard reject."""
    n = len(idx) - 1
    pen, notes = 0.0, []
    last = n - 1 if live else n  # legs [0, last) are finished
    for i in range(min(last, len(req))):
        r = oracle.leg(idx[i], logp[i], idx[i + 1], logp[i + 1], t)
        need = req[i]
        if r["decisive"] is not None and r["decisive"] != need:
            return False, 0.0, [f"leg{i + 1} is :{r['decisive']} but needs :{need}"]
        if r["decisive"] == need:
            continue
        if r["lean"] is not None and r["lean"] != need:
            pen += LEAN_PEN
            notes.append(f"leg{i + 1} leans :{r['lean']} (needs :{need})")
            continue
        if r["kind"] == "mono" and i + 1 < n:
            m1 = abs(logp[i + 1] - logp[i])
            m2 = abs(logp[i + 2] - logp[i + 1])
            ends = i + 1 == len(req)
            if need not in rr_base_labels(rr_rule(m1, m2), ends):
                pen += RR_PEN
                continue
        if r["lean"] is None:
            pen += AMB_PEN
    return True, pen, notes
