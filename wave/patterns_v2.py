"""NEoWave pattern rules, engine v2.

Differences from v1 (wave/patterns.py, left untouched so v1 stays reproducible):
  * every checker also returns `req`: the required sub-structure of each leg
    ('5' impulsive / '3' corrective, CMP-2): impulse 5-3-5-3-5, terminal 3-3-3-3-3,
    zigzag 5-3-5, flat 3-3-5, triangles 3-3-3-3-3, diametric 3x7, complex = parts + x:3.
    The counter checks `req` against the finer zigzag (wave/structure.py).
  * trending impulse wave 2: rules-file behaviour restored (IMP-2, NW-Q1079): wave 2 ends
    at <= 61.8% of wave 1 (+-4% tolerance, RR-0.3) -> deeper is a hard reject. The v1
    61.8-78.6% "penalty only" hack is removed. Deep second waves remain possible only in
    terminals (IMP-2 terminal, up to 99%).
  * terminal base penalty 8 -> 4: v1 penalised terminals because 3-3-3-3-3 was not checked;
    v2 checks it.
  * new patterns (modest): double combination ending in a triangle (W-x-triangle, 9 legs,
    CPX-1), triple zigzag/combination (W-x-Y-x-Z, 11 legs, CMP-3/X-*), diametric
    (7 legs a-g, DIA-1..3).
Rule ids refer to 파동카운팅_조사/neowave_rules.md.
"""
from __future__ import annotations

from . import patterns as v1
from .patterns import TOL, _res, durs, fib_close, hi, legs, lo

R5, R3 = "5", "3"


def _with_req(r, req):
    if r is None:
        return None
    r = dict(r)
    r["req"] = list(req)
    return r


# --------------------------------------------------------------------------- impulse
def check_impulse(p, t, live=False):
    """Trending impulse (IMP-*). Same as v1 except wave 2 <= 61.8% is HARD (IMP-2, Q1079)."""
    n = len(p) - 1
    if n < 2:
        return None
    L, T = legs(p), durs(t)
    done = n if not live else n - 1
    if done >= 2 and L[1] / L[0] > hi(0.618):
        return None  # IMP-2 trending: wave 2 ends at <= 61.8% of wave 1 (Q1079)
    r = v1.check_impulse(p, t, live)
    return _with_req(r, [R5, R3, R5, R3, R5][:n])


def check_terminal(p, t, live=False):
    r = v1.check_terminal(p, t, live)
    if r is None:
        return None
    r = dict(r)
    r["pen"] -= 4.0  # sub-structure 3-3-3-3-3 is verified in v2
    r["notes"] = [x for x in r["notes"] if "not verified" not in x]
    r["req"] = [R3] * (len(p) - 1)
    return r


def check_zigzag(p, t, live=False):
    return _with_req(v1.check_zigzag(p, t, live), [R5, R3, R5])


def check_flat(p, t, live=False):
    return _with_req(v1.check_flat(p, t, live), [R3, R3, R5])


def check_triangle_contracting(p, t, live=False):
    return _with_req(v1.check_triangle_contracting(p, t, live), [R3] * 5)


def check_triangle_expanding(p, t, live=False):
    return _with_req(v1.check_triangle_expanding(p, t, live), [R3] * 5)


# --------------------------------------------------------------------------- complex
def _three(p, t, live=False):
    """Best of zigzag / flat for a 3-leg segment: (result, 'zz'|'fl') or (None, None)."""
    z, f = check_zigzag(p, t, live), check_flat(p, t, live)
    if z and (not f or z["pen"] <= f["pen"]):
        return z, "zz"
    if f:
        return f, "fl"
    return None, None


def check_double(p, t, live=False):
    """Double zigzag / combination W(3)-x-Y(3) (X-1..3, CPX-1). v1 logic + req."""
    r = v1.check_double(p, t, live)
    if r is None:
        return None
    W, _ = _three(p[0:4], t[0:4])
    Y, _ = _three(p[4:8], t[4:8], live)
    return _with_req(r, W["req"] + [R3] + Y["req"])


def check_combination_triangle(p, t, live=False):
    """Double combination ending in a triangle: W(zz/flat) - x - contracting/expanding
    triangle (CPX-1 'almost always ends with a triangle'). 9 legs, complete only."""
    if len(p) != 10 or live:
        return None
    W, wk = _three(p[0:4], t[0:4])
    if W is None:
        return None
    tri = check_triangle_contracting(p[4:10], t[4:10]) or check_triangle_expanding(p[4:10], t[4:10])
    if tri is None:
        return None
    Wlen = abs(p[3] - p[0])
    x = abs(p[4] - p[3])
    if Wlen <= 0 or x / Wlen > hi(0.618):
        return None  # X-3
    T = durs(t)
    pen, notes = 8.0 + 0.5 * (W["pen"] + tri["pen"]), []
    if T[3] > t[3] - t[0]:
        pen += 6; notes.append("T(x)>T(W) (X-1)")
    # the triangle's first leg must go with W (it is the second phase of the same correction)
    d = 1 if p[1] > p[0] else -1
    if d * (p[5] - p[4]) <= 0:
        return None
    return _res("combination-" + wk + "-triangle", pen, 0.0, notes) | {"req": W["req"] + [R3] + [R3] * 5}


def check_triple(p, t, live=False):
    """Triple zigzag / triple combination W-x-Y-x-Z (CMP-3, X-1..3, CPX-1). 11 legs,
    complete only. W, Y, Z are zigzags or flats (no triangles in the first two phases);
    each x <= 61.8% of the correction before it and not equal to it; Y beyond W, Z beyond Y."""
    if len(p) != 12 or live:
        return None
    d = 1 if p[1] > p[0] else -1
    W, wk = _three(p[0:4], t[0:4])
    Y, yk = _three(p[4:8], t[4:8])
    Z, zk = _three(p[8:12], t[8:12])
    if W is None or Y is None or Z is None:
        return None
    Wl, Yl = abs(p[3] - p[0]), abs(p[7] - p[4])
    x1, x2 = abs(p[4] - p[3]), abs(p[8] - p[7])
    if Wl <= 0 or Yl <= 0 or x1 / Wl > hi(0.618) or x2 / Yl > hi(0.618):
        return None  # X-3
    if d * (p[7] - p[3]) <= 0 or d * (p[11] - p[7]) <= 0:
        return None  # each phase carries beyond the previous one
    T = durs(t)
    pen, notes = 10.0 + 0.5 * (W["pen"] + Y["pen"] + Z["pen"]), []
    if T[3] > t[3] - t[0] or T[7] > t[7] - t[4]:
        pen += 6; notes.append("T(x)>T(prior) (X-1)")
    sub = "triple-zigzag" if (wk, yk, zk) == ("zz", "zz", "zz") else "triple-combination"
    return _res(sub, pen, 0.0, notes) | {"req": W["req"] + [R3] + Y["req"] + [R3] + Z["req"]}


def check_diametric(p, t, live=False):
    """Diametric a-g (DIA-1..3), complete only.
    hard: 7 legs; every leg retraces > 61.8% of the previous one (DIA-3); adjacent leg times
    within 61.8-161.8% of each other with at most one exception (DIA-2, Q875); shape is a
    bow-tie (d the longest leg) or a diamond (d the shortest leg) (DIA-1); g <= 161.8% of e.
    soft: T(g) <= T(d)+T(e)+T(f) (DIA-3 / Q3518; time rules are soft in this engine, as v1)."""
    if len(p) != 8 or live:
        return None
    L, T = legs(p), durs(t)
    for i in range(1, 7):
        if L[i] < lo(0.618) * L[i - 1]:
            return None
    bad_t = sum(1 for i in range(1, 7) if not (0.618 * (1 - TOL) <= T[i] / T[i - 1] <= 1.618 * (1 + TOL)))
    if bad_t > 1:
        return None
    others = L[:3] + L[4:]
    if L[3] >= 0.95 * max(others):
        sub = "diametric-bowtie"
    elif L[3] <= 1.05 * min(others):
        sub = "diametric-diamond"
    else:
        return None
    if L[6] > hi(1.618) * L[4]:
        return None
    pen, notes = 8.0, []
    if T[6] > T[3] + T[4] + T[5]:
        pen += 4; notes.append("T(g)>T(d)+T(e)+T(f)")
    return _res(sub, pen, 0.0, notes) | {"req": [R3] * 7}


PATTERNS = {
    "impulse": check_impulse,
    "terminal": check_terminal,
    "zigzag": check_zigzag,
    "flat": check_flat,
    "triangle-c": check_triangle_contracting,
    "triangle-e": check_triangle_expanding,
    "double": check_double,
    "comb-tri": check_combination_triangle,
    "triple": check_triple,
    "diametric": check_diametric,
}

COMPLETE_BY_LEGS = {3: ["zigzag", "flat"], 5: ["impulse", "terminal", "triangle-c", "triangle-e"],
                    7: ["double", "diametric"], 9: ["comb-tri"], 11: ["triple"]}
LIVE_BY_LEGS = {3: ["impulse", "zigzag", "flat"], 4: ["impulse"], 5: ["impulse", "terminal", "triangle-c", "triangle-e"],
                7: ["double"]}
CORRECTIVE_COMPLEX = ("zigzag", "flat", "double", "comb-tri", "triple", "diametric")

# Which checkers can explain a sub-wave sequence of k legs, and what it compacts to (CMP-2)
SUB_FITS = {5: [("impulse", R5), ("terminal", R5), ("triangle-c", R3), ("triangle-e", R3)],
            3: [("zigzag", R3), ("flat", R3)],
            7: [("double", R3), ("diametric", R3)]}
