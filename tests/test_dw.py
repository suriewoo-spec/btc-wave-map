import numpy as np
import pandas as pd

from wave.dw import engine as E


def _ctx(o, h, l, c):
    idx = pd.date_range("2020-01-06", periods=len(o), freq="D", tz="UTC")
    d1 = pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0), index=idx)
    w1 = d1.resample("W-MON", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return E.DCtx(d1, w1, [None] * len(o), [None] * len(w1), None)


def test_stop_first_and_half():
    n = 40
    o = np.full(n, 100.0); h = o + 1; l = o - 1; c = o.copy()
    h[3], l[3] = 130, 70          # both stop and TP inside one day -> stop first
    ctx = _ctx(o, h, l, c)
    t = E.simulate(ctx, 1, 1, 80, 110, 120, half=True, side=0.0)
    assert t["exit_type"] == "stop" and abs(t["pnl"] + 0.2) < 1e-12 and t["exit_bar"] == 3
    h2 = h.copy(); l2 = l.copy(); h2[3], l2[3] = 112, 99; h2[5] = 125
    ctx = _ctx(o, h2, l2, c)
    t = E.simulate(ctx, 1, 1, 80, 110, 120, half=True, side=0.0)
    assert t["exit_type"] == "tp2" and abs(t["pnl"] - (0.5 * 0.1 + 0.5 * 0.2)) < 1e-12
    t = E.simulate(ctx, 1, 1, 80, 110, 120, half=False, side=0.0)
    assert t["exit_type"] == "tp2" and abs(t["pnl"] - 0.2) < 1e-12 and t["exit_bar"] == 5


def test_regime_entry_exit(monkeypatch):
    n = 30
    o = np.linspace(100, 129, n); h = o + 0.5; l = o - 0.5; c = o + 0.2
    ctx = _ctx(o, h, l, c)
    reg = np.zeros(n, int); reg[5:15] = 1; reg[15:20] = -1
    monkeypatch.setattr(ctx, "regime", lambda k: int(reg[k]))
    monkeypatch.setattr(ctx, "dtop", lambda k: None)
    tr = E.run_regime(ctx, 1, n, side=0.0)
    assert [t["dir"] for t in tr] == [1, -1]
    assert tr[0]["entry_bar"] == 6 and tr[0]["exit_bar"] == 15 and tr[0]["exit_open"]
    assert abs(tr[0]["pnl"] - (o[16] / o[6] - 1)) < 1e-12
    trl = E.run_regime(ctx, 1, n, long_only=True, side=0.0)
    assert [t["dir"] for t in trl] == [1]
    eq = E.equity(ctx, tr, 1, n, side=0.0)
    assert len(eq) == n - 1 and eq[0] == 1.0
