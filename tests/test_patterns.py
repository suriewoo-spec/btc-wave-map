"""Synthetic textbook patterns must be recognised; rule-violating ones rejected."""
import math

import numpy as np
import pandas as pd

from wave.counter import enumerate_counts, top_counts
from wave.patterns import (check_double, check_flat, check_impulse, check_terminal,
                           check_triangle_contracting, check_triangle_expanding, check_zigzag)
from wave.zigzag import zigzag

L = math.log


def P(*xs):
    return [L(x) for x in xs]


def times(durs):
    t = [0]
    for d in durs:
        t.append(t[-1] + d)
    return t


# ---------------- textbook point sets (prices, durations) ----------------
# 3rd-extension trending impulse: w1=100->120, w2 -> 110 (50%), w3 -> 160, w4 -> 148, w5 -> 170
IMPULSE = (P(100, 120, 110, 160, 148, 170), times([10, 12, 20, 22, 12]))
# zigzag down: a 100->80, b -> 88 (40%), c -> 68 (c=a in log approx)
ZIGZAG = (P(100, 80, 88, 70), times([10, 14, 12]))
# common flat: a 100->80, b -> 98 (90%), c -> 78
FLAT = (P(100, 80, 98, 78), times([10, 20, 12]))
# contracting triangle: a 100->70, b -> 92, c -> 76, d -> 88, e -> 80
TRIANGLE = (P(100, 70, 92, 76, 88, 80), times([10, 12, 10, 9, 8]))


def test_impulse_valid():
    r = check_impulse(*IMPULSE)
    assert r is not None and r["sub"] == "impulse-ext3"


def test_impulse_rejects_w4_overlap():
    p, t = IMPULSE
    bad = p.copy(); bad[4] = L(118)  # w4 enters w1 territory (w1 end = 120)
    assert check_impulse(bad, t) is None


def test_impulse_rejects_w2_beyond_origin():
    p, t = IMPULSE
    bad = p.copy(); bad[2] = L(99)
    assert check_impulse(bad, t) is None


def test_impulse_rejects_w3_shortest():
    # w1 30%, w3 small, w5 big; no overlap
    p = P(100, 130, 118, 135, 131, 175)
    assert check_impulse(p, times([10, 12, 10, 12, 20])) is None


def test_impulse_rejects_no_extension():
    # w1, w3, w5 all roughly equal -> rule of extension fails (IMP-5)
    p = P(100, 120, 112, 134, 126, 151)
    assert check_impulse(p, times([10, 12, 10, 12, 10])) is None


def test_terminal_requires_overlap():
    p, t = IMPULSE
    assert check_terminal(p, t) is None  # no overlap -> not a terminal
    p2 = P(100, 130, 112, 135, 125, 140)  # w4 (125) inside w1 range (<130)
    assert check_terminal(p2, times([10, 8, 10, 8, 10])) is not None


def test_zigzag_valid_and_flat_rejected():
    assert check_zigzag(*ZIGZAG)["sub"] == "zigzag-normal"
    assert check_flat(*ZIGZAG) is None  # b only 40% of a


def test_zigzag_rejects_deep_b():
    p = P(100, 80, 95, 75)  # b 75% of a
    assert check_zigzag(p, times([10, 14, 12])) is None


def test_flat_valid_and_zigzag_rejected():
    r = check_flat(*FLAT)
    assert r is not None and r["sub"] == "flat-common"
    assert check_zigzag(*FLAT) is None


def test_flat_elongated_rejected_standalone():
    p = P(100, 90, 99, 70)  # c ~ 3.4x a in log -> elongated (only valid inside triangle/complex)
    assert check_flat(p, times([10, 20, 30])) is None


def test_flat_irregular_is_soft_penalty():
    p = P(100, 90, 102, 88)  # b > a start, c beyond b start
    r = check_flat(p, times([10, 20, 15]))
    assert r is not None and r["sub"] == "flat-irregular" and r["pen"] >= 12


def test_triangle_contracting_valid():
    r = check_triangle_contracting(*TRIANGLE)
    assert r is not None and r["sub"].startswith("triangle-contracting")


def test_triangle_rejects_no_bd_overlap():
    p = P(100, 70, 82, 60, 68, 62)  # d (60..68) shares no price with b (70..82)
    assert check_triangle_contracting(p, times([10, 10, 10, 10, 10])) is None


def test_triangle_rejects_b_too_small():
    p = P(100, 70, 74, 60, 68, 64)  # b = ~13% of a
    assert check_triangle_contracting(p, times([10, 10, 10, 10, 10])) is None


def test_triangle_expanding():
    p = P(100, 95, 101, 94, 104, 92.2)
    assert check_triangle_expanding(p, times([5, 6, 8, 9, 12])) is not None
    assert check_triangle_contracting(p, times([5, 6, 8, 9, 12])) is None


def test_double_zigzag():
    p = P(100, 85, 91, 80, 86, 74, 79, 66)
    r = check_double(p, times([8, 10, 9, 6, 8, 10, 9]))
    assert r is not None and r["sub"] == "double-zigzag"


# ---------------- end-to-end: bars -> zigzag -> enumerate -> top count ----------------
def _bars_from_points(prices, durs, seed=0, bar_noise=0.002):
    rng = np.random.default_rng(seed)
    path = [prices[0]]
    for a, b, d in zip(prices[:-1], prices[1:], durs):
        seg = np.linspace(L(a), L(b), d + 1)[1:]
        path.extend(np.exp(seg))
    path = np.array(path)
    hl = np.log(path) + rng.uniform(0, bar_noise, len(path))
    ll = np.log(path) - rng.uniform(0, bar_noise, len(path))
    return hl, ll


def _top_kind(prices, durs, tail=None):
    # add a post-pattern reversal leg so the last pivot gets confirmed
    hl, ll = _bars_from_points(prices + ([tail] if tail else []), durs + ([6] if tail else []))
    z = zigzag(hl, ll, np.full(len(hl), 0.03))
    t = len(hl) - 1
    top, _ = top_counts([z], t, N=11, K=5)
    return top


def test_e2e_impulse_top():
    top = _top_kind([100, 120, 110, 160, 148, 170], [10, 12, 20, 22, 12], tail=158)
    assert any(c.kind == "impulse" and not c.live for c in top[:3])
    assert top[0].kind in ("impulse", "terminal") or any(c.kind == "impulse" for c in top[:2])


def test_e2e_zigzag_found():
    top = _top_kind([100, 80, 88, 70], [10, 14, 12], tail=76)
    assert any(c.kind == "zigzag" and not c.live for c in top)


def test_e2e_flat_found():
    top = _top_kind([100, 80, 98, 78], [10, 20, 12], tail=85)
    assert any(c.kind == "flat" and not c.live for c in top)


def test_e2e_triangle_found():
    top = _top_kind([100, 70, 92, 76, 88, 80], [10, 12, 10, 9, 8], tail=90)
    assert any(c.kind == "triangle-c" and not c.live for c in top)


def test_e2e_in_progress_wave3():
    # waves 1, 2 done, wave 3 unfolding -> live impulse count with invalidation at w1 origin
    hl, ll = _bars_from_points([100, 120, 110, 125], [10, 12, 8])
    z = zigzag(hl, ll, np.full(len(hl), 0.03))
    top, allc = top_counts([z], len(hl) - 1, N=11, K=5)
    imp = [c for c in allc if c.kind == "impulse" and c.live and len(c.idx) == 4]
    assert imp and abs(math.exp(imp[0].invalidation) - 100) < 1.5 and imp[0].next_dir == 1


def test_causal_zigzag_never_uses_future():
    rng = np.random.default_rng(1)
    x = np.cumsum(rng.normal(0, 0.01, 800))
    hl, ll = x + 0.003, x - 0.003
    thr = np.full(800, 0.04)
    full = zigzag(hl, ll, thr)
    for cut in (200, 431, 650):
        part = zigzag(hl[:cut], ll[:cut], thr[:cut])
        k = full.n_known[cut - 1]
        assert list(part.piv_idx) == list(full.piv_idx[:k])
        assert part.live_idx[-1] == full.live_idx[cut - 1]
        assert all(full.piv_known[:k] <= cut - 1)
