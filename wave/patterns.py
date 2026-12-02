"""NEoWave pattern rules.

Every checker receives
    p    : list of log prices of the pattern points (len = legs + 1)
    t    : list of bar indices (time) of the points
    live : True if the LAST point is the running extreme of an unfinished leg
and returns None (hard reject) or a dict {sub, pen, bonus, notes}.

Rule ids refer to 파동카운팅_조사/neowave_rules.md. Hard rules ([C]/[P] rules that the
brief marks as hard) reject; soft rules / guidelines add penalties. Where the rules
file flags a conflict ([U]) we use a penalty, not a reject, and say so in `notes`.
Fibonacci tolerance: +-4% of the ratio (RR-0.3).
"""
from __future__ import annotations

TOL = 0.04


def lo(x):  # lower tolerance edge
    return x * (1 - TOL)


def hi(x):  # upper tolerance edge
    return x * (1 + TOL)


def legs(p):
    return [abs(p[i + 1] - p[i]) for i in range(len(p) - 1)]


def durs(t):
    return [max(1, t[i + 1] - t[i]) for i in range(len(t) - 1)]


def fib_close(r, targets, width=0.08):
    """0..1 closeness of ratio r to the nearest Fibonacci target (relative)."""
    best = min(abs(r - x) / x for x in targets)
    return max(0.0, 1 - best / width)


def _ranges_overlap(a0, a1, b0, b1):
    return min(max(a0, a1), max(b0, b1)) >= max(min(a0, a1), min(b0, b1))


def _res(sub, pen=0.0, bonus=0.0, notes=None):
    return {"sub": sub, "pen": pen, "bonus": bonus, "notes": notes or []}


# --------------------------------------------------------------------------- impulse
def check_impulse(p, t, live=False):
    """Trending impulse (IMP-*, IMP-T*). len(p) in 3..6 (partial) or 6 (complete)."""
    n = len(p) - 1
    if n < 2:
        return None
    d = 1 if p[1] > p[0] else -1
    L, T = legs(p), durs(t)
    pen, bonus, notes = 0.0, 0.0, []
    done = n if not live else n - 1  # number of finished legs
    # IMP-2: wave 2 never retraces 100% of wave 1 (hard). Neely Q1079: trending w2 <= 61.8%.
    if n >= 2:
        r2 = L[1] / L[0]
        if r2 >= 1.0:
            return None
        if done >= 2:
            if r2 > hi(0.786):
                return None  # deeper than 78.6%: terminal territory only (IMP-2, AMB-11)
            if r2 > hi(0.618):
                pen += 15; notes.append("w2>61.8% (Q1079 conflict, AMB-11 -> penalty)")
            bonus += 3 * fib_close(r2, [0.382, 0.5, 0.618])
            if T[1] < T[0]:
                pen += 4; notes.append("T(w2)<T(w1) (IMP-9)")
            elif T[1] > 3 * T[0]:
                pen += 3
    if n >= 3:
        if done >= 3 and L[2] <= L[1]:
            return None  # IMP-3 wave 3 longer than wave 2
        if done >= 3:
            bonus += 3 * fib_close(L[2] / L[0], [1.0, 1.618, 2.618])
    if n >= 4:
        # IMP-6 trending: wave 4 may not enter wave 1 territory (checked on live extreme too)
        if d * (p[4] - p[1]) <= 0:
            return None
        if done >= 4:
            r4 = L[3] / L[2]
            if r4 >= 1:
                return None
            r2 = L[1] / L[0]
            # IMP-8 alternation in severity and time
            if abs(r2 - r4) < 0.12 and 0.67 < T[3] / T[1] < 1.5:
                pen += 6; notes.append("no alternation w2/w4 (IMP-8)")
            if T[3] < T[2]:
                pen += 3
            bonus += 2 * fib_close(r4, [0.236, 0.382, 0.5])
    if n >= 5:
        # IMP-3 wave 3 never the shortest (already violated on the live extreme -> reject)
        if L[2] < L[0] and L[2] < L[4]:
            return None
        if done >= 5:
            if L[4] < lo(0.382) * L[3]:
                return None  # IMP-4
            srt = sorted([L[0], L[2], L[4]], reverse=True)
            # IMP-5 rule of extension (mandatory, hard). AMB-9: base = next-longest.
            if srt[0] < lo(1.618) * srt[1]:
                return None
            ext = [L[0], L[2], L[4]].index(srt[0]) * 2 + 1
            r5 = L[4] / max(L[0], L[2])
            if not (0.382 <= r5 <= 2.618):
                pen += 8; notes.append("w5 outside 38.2-261.8% of max(w1,w3)")
            if ext == 3:
                if L[4] > 0.618 * L[2] * (1 + TOL):
                    pen += 4
                bonus += 2 * fib_close(L[4] / L[0], [0.618, 1.0, 1.618])
            elif ext == 1:
                if L[1] / L[0] > hi(0.382) * 1.1:
                    pen += 5; notes.append("1st-ext but w2 deep (IMP-T1)")
            elif ext == 5:
                if L[3] / L[2] < 0.38:
                    pen += 4
            return _res(f"impulse-ext{ext}", pen, bonus, notes)
    return _res("impulse-partial", pen, bonus, notes)


def check_terminal(p, t, live=False):
    """Terminal impulse / diagonal (TERM-*): 5 legs, wave-4 MUST overlap wave 1/2 range."""
    n = len(p) - 1
    if n < 4:
        return None
    d = 1 if p[1] > p[0] else -1
    L, T = legs(p), durs(t)
    done = n if not live else n - 1
    pen, bonus, notes = 8.0, 0.0, ["terminal: sub-structure 3-3-3-3-3 not verified at this degree"]
    if L[1] / L[0] >= 0.99:
        return None  # IMP-2 terminal w2 < 100%
    if L[2] <= L[1]:
        return None
    if done >= 4:
        if L[3] >= L[2]:
            return None
        # IMP-6 terminal: overlap mandatory (w4 end inside wave-1 price range)
        if d * (p[4] - p[1]) >= 0:
            return None
    if n >= 5:
        if L[2] < L[0] and L[2] < L[4]:
            return None  # wave 3 not the shortest
        if done >= 5:
            if L[4] < lo(0.382) * L[3]:
                return None
            if d * (p[4] - p[1]) >= 0:
                return None
            # shape: contracting (1st-ext, most common) vs expanding (5th-ext)
            if L[0] >= L[2] >= L[4]:
                sub = "terminal-contracting"
                bonus += 2
            elif L[4] >= L[2] >= L[0]:
                sub = "terminal-expanding"
            else:
                sub = "terminal-3rdext"; pen += 4
            return _res(sub, pen, bonus, notes)
    return _res("terminal-partial", pen + 4, bonus, notes)


# --------------------------------------------------------------------------- zigzag / flat
def check_zigzag(p, t, live=False):
    """Zigzag 5-3-5 (ZZ-*)."""
    if len(p) != 4:
        return None
    L, T = legs(p), durs(t)
    rb = L[1] / L[0]
    pen, bonus, notes = 0.0, 0.0, []
    if rb > hi(0.618) or rb < 0.01:
        return None  # ZZ-1 no part of b retraces > 61.8% of a
    rc = L[2] / L[0]
    if rc > hi(2.618):
        return None
    if T[1] < T[0]:
        pen += 8; notes.append("T(b)<T(a): triangle-like (ZZ-2)")
    bonus += 2 * fib_close(rb, [0.382, 0.5, 0.618])
    if live:
        return _res("zigzag-partial", pen, bonus, notes)
    if L[2] <= L[1]:
        return None  # c must go beyond a's end
    if rc < lo(0.382):
        return None
    if rc < lo(0.618):
        sub = "zigzag-truncated"; pen += 10
    elif rc > hi(1.618):
        sub = "zigzag-elongated"; pen += 10; notes.append("elongated zz outside triangle (ZZ-3)")
    else:
        sub = "zigzag-normal"
    bonus += 3 * fib_close(rc, [0.618, 1.0, 1.618])
    if T[2] < T[0]:
        pen += 2
    return _res(sub, pen, bonus, notes)


def check_flat(p, t, live=False):
    """Flat 3-3-5 (FL-*) with variants."""
    if len(p) != 4:
        return None
    d = 1 if p[1] > p[0] else -1
    L, T = legs(p), durs(t)
    rb = L[1] / L[0]
    pen, bonus, notes = 0.0, 0.0, []
    if rb < lo(0.618) or rb > hi(2.618):
        return None  # FL-1 b >= 61.8% of a; running b cap
    rc = L[2] / L[0]
    if rc > hi(2.618):
        return None
    if T[1] < T[0]:
        pen += 8; notes.append("T(b)<T(a) (FL-2)")
    if live:
        return _res("flat-partial", pen + (10 if rb > 1.01 else 0), bonus, notes)
    if rc < lo(0.382):
        return None
    cb = L[2] / L[1]
    # elongated flat: c > 161.8% of a -> only inside triangle/diametric/complex (hard here)
    if rc > hi(1.618):
        return None
    beyond_a_end = d * (p[3] - p[1]) > 0
    if rb < 0.81:
        sub = "flat-bfailure" if cb >= 1 else "flat-doublefailure"
        pen += 2 if cb >= 1 else 6
    elif rb <= 1.0:
        if cb < 1:
            sub = "flat-cfailure"; pen += 3
        elif cb <= hi(1.382):
            sub = "flat-common"
        else:
            sub = "flat-common-long"; pen += 6
    else:  # strong b
        if cb >= 1:
            sub = "flat-irregular"; pen += 12
            notes.append("irregular flat outside triangle/terminal (V1 soft penalty)")
            if rb > hi(1.382):
                pen += 10
        elif beyond_a_end:
            sub = "flat-running"; pen += 8
        else:
            sub = "flat-irregularfailure"; pen += 5
    if T[2] > T[0] + T[1]:
        pen += 4  # GEN-1
    bonus += 2 * fib_close(rc, [0.618, 1.0, 1.382])
    return _res(sub, pen, bonus, notes)


# --------------------------------------------------------------------------- triangles
def _tri_common(p, t, live):
    L, T = legs(p), durs(t)
    n = len(L)
    rb = L[1] / L[0]
    if rb < lo(0.382) or rb > hi(2.618):
        return None  # TR-1 b 38.2-261.8% of a
    # TR-1: d shares part of b's price range (hard, Q2008)
    if n >= 4 and not (live and n == 4):
        if not _ranges_overlap(p[1], p[2], p[3], p[4]):
            return None
    rets = [L[i] / L[i - 1] >= lo(0.5) for i in range(1, n)]
    done = n if not live else n - 1
    if done >= 5:
        if sum(rets) < 3:
            return None  # TR-1 at least 3 of 4 legs retrace >= 50%
    else:
        if sum(rets[: done - 1]) < (done - 1) - 1:
            return None
    return L, T


def check_triangle_contracting(p, t, live=False):
    if len(p) != 6:
        return None
    r = _tri_common(p, t, live)
    if r is None:
        return None
    L, T = r
    pen, bonus, notes = 4.0, 0.0, []
    # TR-3: a is the longest of a, c, e ; c never the shortest (Q225)
    if L[2] > L[0] * hi(1.0):
        return None
    if T[1] < T[0] and L[1] / L[0] > hi(0.618):
        pen += 6; notes.append("T(b)<T(a) with b>61.8% (AMB-7 penalty)")
    if abs(L[1] / L[0] - 0.618) < 0.02:
        pen += 3
    bonus += 3 * fib_close(L[2] / L[0], [0.618])
    if live:
        if L[4] >= L[2] * hi(1.0):
            return None  # e already longer than c
        return _res("triangle-contracting-partial", pen, bonus, notes)
    if not (L[4] < L[2] and L[4] >= lo(0.382) * L[2]):
        return None  # e 38.2-99% of c, shortest of a,c,e
    if L[2] < L[4]:
        return None
    if T[4] > T[1] + T[2] + T[3]:
        pen += 4  # TR-1 time cap
    eq = sorted(L)
    if any(abs(eq[i + 2] / eq[i] - 1) < 0.05 for i in range(3)):
        pen += 5  # no three legs equal
    # c and e must not break the b-d line (soft)
    sub = "triangle-contracting"
    if L[1] > L[0]:
        sub = "triangle-contracting-irregular" if L[1] < max(L[2], L[3]) else "triangle-running"
    return _res(sub, pen, bonus, notes)


def check_triangle_expanding(p, t, live=False):
    if len(p) != 6:
        return None
    r = _tri_common(p, t, live)
    if r is None:
        return None
    L, T = r
    pen, bonus, notes = 8.0, 0.0, []
    # TR-4: c 101-161.8% of a ; a or b smallest ; e > c mandatory
    if not (L[2] > L[0] * 1.01 and L[2] <= hi(1.618) * L[0]):
        return None
    if min(L[0], L[1]) > min(L[2], L[3]):
        return None
    for i in range(3):
        if L[i] < lo(0.5) * L[i + 1] and not (live and i + 1 == 4):
            return None
    if live:
        return _res("triangle-expanding-partial", pen, bonus, notes)
    if not (L[4] > L[2] * 1.01 and L[4] <= hi(2.618) * L[2]):
        return None
    bonus += 2 * fib_close(L[4] / L[2], [1.272, 1.618])
    return _res("triangle-expanding", pen, bonus, notes)


# --------------------------------------------------------------------------- complex
def check_double(p, t, live=False):
    """Double zigzag / combination: W(3) - x(1) - Y(3). (X-*, CPX-1). Kept simple."""
    if len(p) != 8:
        return None
    d = 1 if p[1] > p[0] else -1
    W, Y = p[0:4], p[4:8]
    wz, wf = check_zigzag(W, t[0:4]), check_flat(W, t[0:4])
    yz, yf = check_zigzag(Y, t[4:8], live), check_flat(Y, t[4:8], live)
    if not (wz or wf) or not (yz or yf):
        return None
    Wlen = abs(p[3] - p[0])
    x = abs(p[4] - p[3])
    if Wlen <= 0 or x / Wlen > hi(0.618):
        return None  # X-3 x <= 61.8% of prior correction
    T = durs(t)
    pen, bonus, notes = 6.0, 0.0, []
    if T[3] > t[3] - t[0]:
        pen += 6; notes.append("T(x)>T(W) (X-1)")
    if wz and yz:
        sub, base = "double-zigzag", min(wz["pen"], 99) + min(yz["pen"], 99)
    elif wz and yf:
        sub, base = "combination-zz-flat", wz["pen"] + yf["pen"] + 4
    elif wf and yz:
        sub, base = "combination-flat-zz", wf["pen"] + yz["pen"] + 8
    else:
        sub, base = "double-flat", wf["pen"] + yf["pen"] + 6
    pen += 0.5 * base
    if live:
        return _res(sub + "-partial", pen, bonus, notes)
    if d * (p[7] - p[3]) <= 0:
        return None  # Y must carry beyond W's end
    ry = abs(p[7] - p[4]) / Wlen
    if 0.618 <= ry <= 1.618:
        bonus += 2 * fib_close(ry, [1.0, 0.618, 1.618])
    else:
        pen += 4
    return _res(sub, pen, bonus, notes)


# pattern registry: name -> (checker, legs)
PATTERNS = {
    "impulse": check_impulse,
    "terminal": check_terminal,
    "zigzag": check_zigzag,
    "flat": check_flat,
    "triangle-c": check_triangle_contracting,
    "triangle-e": check_triangle_expanding,
    "double": check_double,
}

# which patterns to try for a path with k legs, complete or live
COMPLETE_BY_LEGS = {3: ["zigzag", "flat"], 5: ["impulse", "terminal", "triangle-c", "triangle-e"], 7: ["double"]}
LIVE_BY_LEGS = {3: ["impulse", "zigzag", "flat"], 4: ["impulse"], 5: ["impulse", "terminal", "triangle-c", "triangle-e"],
                7: ["double"]}
