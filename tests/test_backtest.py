"""Trade simulation conventions: next-open fill, stop-first in ambiguous bars, costs, BE."""
import numpy as np
import pandas as pd

from wave.backtest import SIDE, Market, simulate_trade


def mk(o, h, l, c):
    n = len(o)
    idx = pd.date_range("2024-01-01", periods=n, freq="h", tz="UTC")
    h1 = pd.DataFrame(dict(open=o, high=h, low=l, close=c), index=idx)
    z = np.zeros(n)
    return Market(h1, np.array(o, float), np.array(h, float), np.array(l, float), np.array(c, float),
                  z, z.astype(int), z, z.astype(int), z * np.nan, z * np.nan)


def test_stop_first_when_both_hit_same_bar():
    m = mk([100, 100, 100], [101, 115, 101], [99, 90, 99], [100, 100, 100])
    tr = simulate_trade(m, 1, 1, 95, 110, 120)
    assert abs(tr["pnl"] - (-0.05 - 2 * SIDE)) < 1e-9


def test_half_tp1_then_tp2():
    m = mk([100, 100, 105, 112], [101, 104, 111, 121], [99, 99, 104, 111], [100, 103, 110, 120])
    tr = simulate_trade(m, 1, 1, 95, 110, 120)
    exp = 0.5 * (0.10 - 2 * SIDE) + 0.5 * (0.20 - 2 * SIDE)
    assert abs(tr["pnl"] - exp) < 1e-9


def test_breakeven_after_tp1():
    m = mk([100, 100, 105, 101], [101, 104, 111, 102], [99, 99, 104, 99], [100, 103, 110, 100])
    tr = simulate_trade(m, 1, 1, 95, 110, 120, be=True)
    exp = 0.5 * (0.10 - 2 * SIDE) + 0.5 * (0.0 - 2 * SIDE)
    assert abs(tr["pnl"] - exp) < 1e-9


def test_short_gap_through_stop_fills_at_open():
    m = mk([100, 100, 108], [101, 101, 109], [99, 99, 107], [100, 100, 108])
    tr = simulate_trade(m, 1, -1, 105, 90, 80)
    assert abs(tr["pnl"] - (-0.08 - 2 * SIDE)) < 1e-9
