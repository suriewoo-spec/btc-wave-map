"""Post-holdout extras: dynamic invalidation exit and volume profile (매물대)."""
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd

from wave.backtest import Market, simulate_trade
from wave.extras import _continues, _fixed, apply_vp, simulate_ext, volume_profile


def mk(o, h, l, c):
    n = len(o)
    idx = pd.date_range("2024-01-01", periods=n, freq="h", tz="UTC")
    z = np.zeros(n)
    return Market(pd.DataFrame(dict(open=o, high=h, low=l, close=c), index=idx), np.array(o, float),
                  np.array(h, float), np.array(l, float), np.array(c, float), z, z.astype(int), z, z.astype(int),
                  z * np.nan, z * np.nan)


def test_simulate_ext_equals_backtest_without_forced_exit():
    rng = np.random.default_rng(5)
    for trial in range(60):
        n = 400
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
        o = np.r_[100, c[:-1]]
        h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.005, n)))
        l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.005, n)))
        m = mk(o, h, l, c)
        d = 1 if trial % 2 else -1
        e = 3
        args = (o[e] * (1 - d * 0.03), o[e] * (1 + d * 0.03), o[e] * (1 + d * 0.07))
        a = simulate_trade(m, e, d, *args, be=trial % 3 == 0)
        b = simulate_ext(m, e, d, *args, be=trial % 3 == 0, forced=None)
        assert abs(a["pnl"] - b["pnl"]) < 1e-12 and a["exit_bar"] == b["exit_bar"]


def test_forced_exit_at_open():
    m = mk([100, 100, 101, 103], [101, 102, 102, 104], [99, 99, 100, 102], [100, 101, 101, 103])
    t = simulate_ext(m, 1, 1, 90, 120, 130, be=False, forced=3)
    assert t["exit_bar"] == 3 and t["forced"] and abs(t["parts"][0][1] - (103 / 100 - 1 - 2 * 0.0007)) < 1e-12


def test_stop_before_forced_exit_wins():
    m = mk([100, 100, 95, 103], [101, 101, 96, 104], [99, 94, 90, 102], [100, 95, 92, 103])
    t = simulate_ext(m, 1, 1, 95, 120, 130, be=False, forced=3)
    assert t["exit_bar"] == 1 and not t["forced"]


def test_count_continuation_prefix_match():
    orig = NS(kind="impulse", idx=[10, 20, 30, 40], live=True)
    grown = NS(kind="impulse", idx=[10, 20, 30, 45, 50], live=True)
    other = NS(kind="impulse", idx=[10, 22, 30, 45], live=True)
    assert _continues(_fixed(orig), [grown]) and not _continues(_fixed(orig), [other])


def _vp_market():
    # 200 bars ranging 100-101 (heavy node), then 50 bars trending to 110 (thin)
    o = np.r_[np.full(200, 100.5), np.linspace(101, 110, 50)]
    c = o + 0.1
    h, l = np.maximum(o, c) + 0.3, np.minimum(o, c) - 0.3
    vol = np.r_[np.full(200, 10.0), np.full(50, 1.0)]
    return mk(o, h, l, c), vol


def test_volume_profile_poc_and_hvn():
    m, vol = _vp_market()
    vp = volume_profile(m, vol, 250, 30)
    assert 99.9 < vp["poc"] < 101.2 and vp["val"] < vp["poc"] < vp["vah"]
    assert any(99.9 < p < 101.2 and s >= 2.5 for p, s in vp["hvn"])


def test_vp_short_tp_moves_to_node_and_filter_and_stop():
    m, vol = _vp_market()
    vp = volume_profile(m, vol, 250, 30)
    # short from 110 with TP1 95: node at ~100.5 is closer -> TP1 just above it
    s, t1, t2, skip = apply_vp(vp, -1, 110.0, 113.0, 95.0, 90.0, 0.12, dict(tp=True))
    assert not skip and 100.4 < t1 < 101.8 and t2 == 90.0
    # filter: strong node 9.5 away, risk 3, filt_x 4 -> within 12 -> skip
    assert apply_vp(vp, -1, 110.0, 113.0, 95.0, 90.0, 0.12, dict(filt=True, filt_x=4.0))[3]
    assert not apply_vp(vp, -1, 110.0, 113.0, 95.0, 90.0, 0.12, dict(filt=True, filt_x=1.0))[3]
    # long from 104, nearest node behind ~100.5 -> stop just below it (within 12%)
    s, *_ = apply_vp(vp, 1, 104.0, 98.0, 110.0, 115.0, 0.12, dict(stop=True))
    assert 99.5 < s < 101.2
