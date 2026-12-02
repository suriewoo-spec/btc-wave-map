"""Engine v2 rules: wave-2 rule restored, req structures, new patterns, sub-wave structure."""
import math

import numpy as np

from wave import patterns as v1
from wave import patterns_v2 as v2
from wave.counter_v2 import CounterV2
from wave.structure import (StructureOracle, check_structure, classify_points, rr_base_labels, rr_rule)
from wave.zigzag import zigzag

L = math.log


def P(*xs):
    return [L(x) for x in xs]


def times(durs):
    t = [0]
    for d in durs:
        t.append(t[-1] + d)
    return t


IMPULSE = (P(100, 120, 110, 160, 148, 170), times([10, 12, 20, 22, 12]))


# ------------------------------------------------------------ item 3: wave-2 rule (IMP-2, Q1079)
def test_w2_deeper_than_618_rejected_in_v2_but_only_penalised_in_v1():
    p = P(100, 120, 106, 160, 148, 175)  # w2 ~ 72% of w1 (log)
    t = times([10, 12, 20, 22, 12])
    assert v1.check_impulse(p, t) is not None          # v1: penalty hack
    assert v2.check_impulse(p, t) is None              # v2: rules file, hard
    assert v2.check_impulse(p[:4], t[:4], live=True) is None


def test_w2_at_618_within_tolerance_kept():
    w1 = L(120) - L(100)
    p = [L(100), L(120), L(120) - 0.63 * w1, L(160), L(148), L(175)]
    assert v2.check_impulse(p, times([10, 12, 20, 22, 12])) is not None


# ------------------------------------------------------------ req lists (CMP-2)
def test_req_structures():
    assert v2.check_impulse(*IMPULSE)["req"] == ["5", "3", "5", "3", "5"]
    assert v2.check_zigzag(P(100, 80, 88, 70), times([10, 14, 12]))["req"] == ["5", "3", "5"]
    assert v2.check_flat(P(100, 80, 98, 78), times([10, 20, 12]))["req"] == ["3", "3", "5"]
    assert v2.check_triangle_contracting(P(100, 70, 92, 76, 88, 80), times([10, 12, 10, 9, 8]))["req"] == ["3"] * 5
    assert v2.check_terminal(P(100, 130, 112, 135, 125, 140), times([10, 8, 10, 8, 10]))["req"] == ["3"] * 5
    r = v2.check_double(P(100, 85, 91, 80, 86, 74, 79, 66), times([8, 10, 9, 6, 8, 10, 9]))
    assert r["req"] == ["5", "3", "5", "3", "5", "3", "5"]


def test_terminal_penalty_lower_than_v1():
    p, t = P(100, 130, 112, 135, 125, 140), times([10, 8, 10, 8, 10])
    assert v2.check_terminal(p, t)["pen"] == v1.check_terminal(p, t)["pen"] - 4


# ------------------------------------------------------------ item 2: new patterns
def test_combination_ending_in_triangle():
    # W zigzag down 100->80 (b 88), x up to 86, then contracting triangle 86->74->83->76->81->77.5
    p = P(100, 80, 88, 70, 78, 66, 75, 68, 73, 70)
    t = times([10, 14, 12, 8, 10, 9, 8, 7, 6])
    r = v2.check_combination_triangle(p, t)
    assert r is not None and r["sub"].startswith("combination-zz-triangle")
    assert r["req"] == ["5", "3", "5", "3"] + ["3"] * 5


def test_combination_rejects_big_x():
    p = P(100, 80, 88, 70, 95, 83, 92, 85, 90, 87)  # x retraces ~83% of W
    assert v2.check_combination_triangle(p, times([10, 14, 12, 8, 10, 9, 8, 7, 6])) is None


def test_triple_zigzag():
    p = P(100, 85, 91, 80, 86, 74, 79, 66, 71, 60, 64, 52)
    t = times([8, 10, 9, 6, 8, 10, 9, 6, 8, 10, 9])
    r = v2.check_triple(p, t)
    assert r is not None and r["sub"] == "triple-zigzag" and len(r["req"]) == 11


def test_triple_rejects_second_x_too_big():
    p = P(100, 85, 91, 80, 86, 74, 79, 66, 80, 60, 64, 52)  # x2 retraces > 61.8% of Y
    assert v2.check_triple(p, times([8, 10, 9, 6, 8, 10, 9, 6, 8, 10, 9])) is None


def test_triple_rejects_no_progress():
    p = P(100, 85, 91, 80, 86, 74, 79, 66, 71, 64, 68, 67)  # Z ends above Y's end
    assert v2.check_triple(p, times([8] * 11)) is None


def test_diametric_bowtie_and_diamond():
    bow = P(100, 92, 102, 88, 106, 92, 101, 95)   # legs grow to d, then shrink
    r = v2.check_diametric(bow, times([10, 11, 10, 12, 11, 10, 11]))
    assert r is not None and r["sub"] == "diametric-bowtie" and r["req"] == ["3"] * 7
    dia = P(100, 84, 98, 88, 95, 85, 99, 84)      # legs shrink to d, then grow
    r = v2.check_diametric(dia, times([10, 11, 10, 12, 11, 10, 11]))
    assert r is not None and r["sub"] == "diametric-diamond"


def test_diametric_rejects_dissimilar_time_and_shallow_retrace():
    bow = P(100, 92, 102, 88, 106, 92, 101, 95)
    assert v2.check_diametric(bow, times([10, 30, 10, 30, 11, 10, 11])) is None  # time
    shallow = P(100, 92, 95, 88, 106, 92, 101, 95)  # b retraces ~37% of a
    assert v2.check_diametric(shallow, times([10, 11, 10, 12, 11, 10, 11])) is None


# ------------------------------------------------------------ Retracement Rules
def test_rr_rule_numbers():
    assert rr_rule(1, 0.2) == 1 and rr_rule(1, 0.5) == 2 and rr_rule(1, 0.62) == 3
    assert rr_rule(1, 0.8) == 4 and rr_rule(1, 1.2) == 5 and rr_rule(1, 2.0) == 6 and rr_rule(1, 3.0) == 7
    assert rr_base_labels(1, False) == {"5"} and rr_base_labels(4, False) == {"3"}
    assert rr_base_labels(6, True) == {"3", "5"} and rr_base_labels(6, False) == {"3"}


# ------------------------------------------------------------ item 1: sub-structure classification
def _nest(a, b, fr):
    """Absolute log points inside leg a->b from fractional signed legs fr (sum = 1)."""
    pts, x = [a], a
    for f in fr:
        x = x + f * (b - a)
        pts.append(x)
    pts[-1] = b
    return pts


S5 = [0.22, -0.11, 0.66, -0.17, 0.40]          # trending impulse, 3rd extended
S3_DEEP = [0.6, -0.5, 0.9]                      # flat-like: b 83% of a -> decisive :3
S3_ZZ = [0.6, -0.3, 0.7]                        # zigzag, shallow b -> lean :3
S3_LONGC = [0.3, -0.1, 0.8]                     # shallow b, c >> a -> lean :5 (hidden impulse)
TRI = [0.7, -0.5, 0.55, -0.4, 0.15]             # contracting triangle drifting up


def _cls(fr):
    lp = _nest(0.0, 1.0, fr)
    return classify_points(list(range(0, 10 * len(lp), 10)), lp)


def test_classify_impulse_is_decisive_5():
    assert _cls(S5)["decisive"] == "5"


def test_classify_deep_three_is_decisive_3():
    assert _cls(S3_DEEP)["decisive"] == "3"


def test_classify_shallow_three_leans():
    assert _cls(S3_ZZ)["decisive"] is None and _cls(S3_ZZ)["lean"] == "3"
    assert _cls(S3_LONGC)["decisive"] is None and _cls(S3_LONGC)["lean"] == "5"


def test_classify_triangle_is_3():
    r = classify_points(list(range(0, 60, 10)), _nest(0.0, 0.25, [1.0, -0.71, 0.79, -0.57, 0.49]))
    assert r["has3"] and r["decisive"] in ("3", None)


def test_classify_monowave_ambiguous():
    r = classify_points([0, 10], [0.0, 1.0])
    assert r["kind"] == "mono" and r["decisive"] is None and r["lean"] is None


# ------------------------------------------------------------ end-to-end on bars
MAIN = [0.0, 0.20, 0.10, 0.50, 0.42, 0.66]  # impulse in log: w1 .2, w2 .1 (50%), w3 .4, w4 .08, w5 .24


def _bars(points, per_unit=400, noise=0.0004, seed=0):
    rng = np.random.default_rng(seed)
    path = [points[0]]
    for a, b in zip(points[:-1], points[1:]):
        d = max(3, int(abs(b - a) * per_unit))
        path.extend(np.linspace(a, b, d + 1)[1:])
    path = np.array(path)
    return path + rng.uniform(0, noise, len(path)), path - rng.uniform(0, noise, len(path))


def _build(subs, tail=0.50):
    """Main impulse whose leg i is subdivided by subs[i]; plus a reversal tail."""
    pts = [MAIN[0]]
    for i in range(5):
        pts.extend(_nest(MAIN[i], MAIN[i + 1], subs[i])[1:])
    pts.append(tail)
    return pts


def _zzs(hl, ll):
    thr = lambda x: np.full(len(hl), x)
    return [zigzag(hl, ll, thr(0.012)), zigzag(hl, ll, thr(0.06)), zigzag(hl, ll, thr(0.5)), zigzag(hl, ll, thr(0.9))]


def _impulse_path_structure(subs):
    hl, ll = _bars(_build(subs))
    zzs = _zzs(hl, ll)
    z, t = zzs[1], len(hl) - 1
    nk = int(z.n_known[t])
    pi, pp = list(z.piv_idx[:nk]), list(z.piv_price[:nk])
    # find the 6 main points among the coarse pivots (closest prices in order)
    path, j = [], 0
    for target in MAIN:
        while abs(pp[j] - target) > 0.03:
            j += 1
        path.append(j); j += 1
    idx, lp = [pi[k] for k in path], [pp[k] for k in path]
    return check_structure(["5", "3", "5", "3", "5"], idx, lp, False, StructureOracle(zzs[0]), t), zzs, t


def test_e2e_well_formed_impulse_passes_structure():
    (ok, pen, notes), zzs, t = _impulse_path_structure([S5, S3_ZZ, S5, [1.0], S5])
    assert ok and pen < 12


def test_e2e_impulse_with_corrective_wave1_rejected():
    (ok, _, notes), _, _ = _impulse_path_structure([S3_DEEP, S3_ZZ, S5, [1.0], S5])
    assert not ok and "leg1" in notes[0]


def test_e2e_counter_v2_finds_impulse_and_not_with_bad_wave3():
    hl, ll = _bars(_build([S5, S3_ZZ, S5, [1.0], S5]))
    top, allc = CounterV2(_zzs(hl, ll)).top_counts(len(hl) - 1, N=11, K=5)
    good = [c for c in allc if c.kind == "impulse" and not c.live and len(c.idx) == 6 and c.level == 0]
    assert good
    hl, ll = _bars(_build([S5, S3_ZZ, S3_DEEP, [1.0], S5]))
    _, allc = CounterV2(_zzs(hl, ll)).top_counts(len(hl) - 1, N=11, K=5)
    bad = [c for c in allc if c.kind == "impulse" and not c.live and len(c.idx) == 6 and c.level == 0
           and abs(c.logp[3] - c.logp[0] - 0.5) < 0.03]
    assert not bad


def test_oracle_is_causal():
    hl, ll = _bars(_build([S5, S3_ZZ, S5, [1.0], S5]))
    zzs = _zzs(hl, ll)
    o = StructureOracle(zzs[0])
    z = zzs[0]
    a, b = 0, int(z.piv_idx[-1])
    early = o.inner_points(a, b, t=b // 3)
    assert all(z.piv_known[q] <= b // 3 for q in early)
