"""Engine v3 (multi-degree nesting) unit tests with synthetic nested patterns."""
import math

import numpy as np
import pandas as pd

from wave.counter import Count
from wave.v3 import bt3, nest
from wave.v3.data import resample
from wave.v3.degrees import STEP, closed_index

DAY = 86400 * 10**9


def mk(kind, days, prices, live, nd, score=100.0, sub=None, inv=None):
    """Count whose bar index == day number (times array = day * DAY)."""
    lp = [math.log(p) for p in prices]
    d = 1 if lp[1] > lp[0] else -1
    c = Count(kind, sub or kind, 0, list(days), lp, live, score, d)
    c.next_dir = nd
    c.invalidation = math.log(inv) if inv else lp[0]
    c.targets = []
    return c


TIMES = np.arange(0, 400) * DAY


def info(c, now_day):
    return nest.SlotInfo(c, TIMES, now_day * DAY)


# parent: daily impulse up, waves 1-2 done, wave 3 unfolding (live) from day 60
PARENT = mk("impulse", [0, 40, 60, 120], [100, 150, 120, 200], True, 1, inv=100)


def test_child_matching_parent_wave3_scores_high():
    good = mk("impulse", [60, 75, 85, 119], [120, 140, 130, 199], True, 1, inv=120)   # same leg, :5
    bad = mk("zigzag", [60, 75, 85, 119], [120, 140, 130, 199], True, 1, inv=130)     # same leg, :3 in :5
    P = info(PARENT, 120)
    sg, why = nest.nest_score(P, info(good, 120), detail=True)
    sb = nest.nest_score(P, info(bad, 120))
    assert any("match" in w for w in why)
    assert sg > sb + 8


def test_counter_trend_correction_inside_slot_is_consistent():
    P = info(PARENT, 120)
    corr = mk("zigzag", [100, 106, 110, 116], [190, 175, 182, 168], False, 1, inv=168)   # wave (2)/(4) down inside 3
    imp_down = mk("impulse", [100, 104, 106, 110, 112, 116], [190, 180, 185, 172, 176, 168], False, 1, inv=168)
    s_corr, why = nest.nest_score(P, info(corr, 120), detail=True)
    s_imp = nest.nest_score(P, info(imp_down, 120))
    assert any("inside/counter :3" in w for w in why)
    assert s_corr > s_imp + 8   # a 5-wave decline inside a :5 up-slot contradicts the parent


def test_child_crossing_parent_boundaries_is_penalised():
    P = info(PARENT, 120)
    cross = mk("zigzag", [30, 45, 55, 70], [140, 125, 135, 118], False, 1)
    s, why = nest.nest_score(P, info(cross, 120), detail=True)
    assert any("cross" in w for w in why) and s < 0


def test_child_bigger_than_parent_degree_penalised():
    P = info(mk("zigzag", [100, 103, 106, 120], [200, 180, 190, 170], True, -1, inv=190), 120)
    big = mk("impulse", [100, 160, 200, 260, 300, 360], [200, 150, 180, 120, 140, 100], False, 1)
    _, why = nest.nest_score(P, info(big, 360), detail=True)
    assert any("time ratio>1" in w for w in why)


def _chain(c4_live_zz=True, confirm=True):
    W = mk("impulse", [0, 100, 150, 300], [10, 100, 50, 300], True, 1, inv=10)
    D = PARENT
    H4 = mk("zigzag", [100, 106, 110, 116], [190, 175, 182, 168], True, -1, inv=182)  # live C down
    H1 = (mk("zigzag", [100, 106, 110, 116], [190, 176, 183, 168], False, 1, inv=168) if confirm
          else mk("impulse", [110, 112, 113, 116], [183, 178, 180, 168], True, -1, inv=183))
    return [info(W, 120), info(D, 120), info(H4, 120), info(H1, 120)]


def test_votes_counter_trend_degree_agrees_only_when_lower_degree_completes_it():
    v = nest.votes(_chain(confirm=True), 1)
    assert v == {"1w": 1, "1d": 1, "4h": 1, "1h": 1}
    v2 = nest.votes(_chain(confirm=False), 1)
    assert v2["4h"] == 0 and v2["1h"] == 0


def test_agreement_rules():
    v = {"1w": 0, "1d": 1, "4h": 1, "1h": 1}
    assert bt3.agrees(v, "any3") and bt3.agrees(v, "any3+1d") and bt3.agrees(v, "any3+4h")
    assert not bt3.agrees(v, "all4")
    v = {"1w": 1, "1d": 0, "4h": 1, "1h": 1}
    assert bt3.agrees(v, "any3") and not bt3.agrees(v, "any3+1d")
    v = {"1w": None, "1d": 1, "4h": 1, "1h": 0}
    assert not bt3.agrees(v, "any3")


class _Nr(nest.Nester):
    pass


def test_scenario_prefers_consistent_nesting_over_slightly_better_single_count():
    nr = nest.Nester({g: TIMES for g in nest.DEG_ORDER})
    D = PARENT
    good4 = mk("impulse", [60, 75, 85, 119], [120, 140, 130, 199], True, 1, score=98, inv=120)
    bad4 = mk("zigzag", [60, 75, 85, 119], [120, 140, 130, 199], True, -1, score=100, inv=130)
    sc = nr.scenarios({"1w": [], "1d": [D], "4h": [bad4, good4], "1h": []}, 120 * DAY, top=2)
    assert sc[0]["chain"][2].c is good4
    assert sc[0]["chain"][0] is None


def test_closed_index_is_causal_for_weekly_bars():
    idx = pd.date_range("2024-01-01", periods=4, freq="7D", tz="UTC")  # Mondays
    t = pd.DatetimeIndex([pd.Timestamp("2024-01-07 23:00", tz="UTC"), pd.Timestamp("2024-01-08 00:00", tz="UTC"),
                          pd.Timestamp("2024-01-15 01:00", tz="UTC")])
    k = closed_index(idx, STEP["1w"], t.values.astype("datetime64[ns]").astype(np.int64))
    assert list(k) == [-1, 0, 1]


def test_weekly_resample_monday_aligned():
    i = pd.date_range("2024-01-01", periods=24 * 14, freq="h", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": np.arange(len(i)) + 2.0, "low": 0.5, "close": 1.0, "volume": 1.0}, index=i)
    w = resample(resample(df, "1D"), "1W")
    assert list(w.index.dayofweek) == [0, 0] and w["high"].iloc[0] == 24 * 7 + 1.0


def test_targets_nearest_higher_degree_beyond_1R_and_fallback():
    e = dict(d=1, hd=[(101.0, "4h"), (106.0, "4h"), (110.0, "1d")], h1t=[104.0])
    tp1, tp2, src = bt3.targets_for(e, 100.0, 4.0)
    assert (tp1, tp2, src) == (106.0, 110.0, "hd")
    e = dict(d=-1, hd=[], h1t=[])
    tp1, tp2, src = bt3.targets_for(e, 100.0, 2.0)
    assert src == "R" and tp1 == 97.0 and tp2 == 95.0


def test_entry_types():
    assert bt3.entry_type(mk("zigzag", [0, 1, 2, 3], [10, 8, 9, 7], False, 1)) == "T1"
    assert bt3.entry_type(mk("impulse", [0, 1, 2, 3], [10, 12, 11, 13], True, 1)) == "T2"
    assert bt3.entry_type(mk("impulse", [0, 1, 2, 3, 4, 5], [10, 12, 11, 14, 13, 15], False, -1)) is None


def _synthetic_1h(n=1600, seed=3):
    """Nested synthetic waves: a big 5-wave advance whose waves subdivide, plus noise."""
    rng = np.random.default_rng(seed)
    knots = [0, 0.18, 0.11, 0.42, 0.33, 0.55, 0.30, 0.42, 0.25]
    xs = np.linspace(0, n - 1, len(knots))
    base = np.interp(np.arange(n), xs, knots)
    sub = 0.02 * np.sin(np.arange(n) / 23.0) + 0.012 * np.sin(np.arange(n) / 7.0)
    lp = math.log(100) + base + sub + np.cumsum(rng.normal(0, 0.002, n))
    c = np.exp(lp)
    o = np.concatenate([[c[0]], c[:-1]])
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.002, n)))
    l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.002, n)))
    i = pd.date_range("2021-01-04", periods=n, freq="h", tz="UTC")
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": 1.0}, index=i)


def test_events_are_causal_on_synthetic_nested_series():
    from wave.v3.degrees import snapshots_deg
    full = _synthetic_1h()
    fund = pd.DataFrame({"rate": pd.Series(dtype=float)}, index=pd.DatetimeIndex([], tz="UTC"))

    def frames(h1):
        h4 = resample(h1, "4h"); d1 = resample(h1, "1D"); w1 = resample(d1, "1W")
        last = h1.index[-1] + pd.Timedelta("1h")
        h4 = h4[h4.index + pd.Timedelta("4h") <= last]; d1 = d1[d1.index + pd.Timedelta("1D") <= last]
        w1 = w1[w1.index + pd.Timedelta("7D") <= last]
        return dict(h1=h1, h4=h4, d1=d1, w1=w1, fund=fund)

    def events(h1, j0):
        fr = frames(h1)
        sn = {"1w": [None] * len(fr["w1"]),
              "1d": snapshots_deg(fr["d1"], 2.0, 13, "t", 20, use_cache=False),
              "4h": snapshots_deg(fr["h4"], 2.0, 13, "t", 60, use_cache=False),
              "1h": snapshots_deg(h1, 2.0, 13, "t", j0, use_cache=False)}
        ctx = bt3.Ctx(fr, sn)
        return bt3.build_events(ctx, j0, len(h1))

    cut = 1450
    a = events(full.iloc[:cut], 1250)
    b = events(full, 1250)
    for j, e in a.items():
        if j < cut - 1:
            assert j in b and b[j]["key"] == e["key"] and b[j]["votes"] == e["votes"] and b[j]["d"] == e["d"]
    assert all(j in a for j in b if j < cut - 1)
