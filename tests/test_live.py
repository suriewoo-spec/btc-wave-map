"""Paper runner: ledger fill logic (mirrors the backtest), gap replay, message diffing, ntfy dry run."""
import copy
import json
import math

import numpy as np
import pandas as pd

from live import paper
from live.notify import TAG, build_messages, send_ntfy
from live.paper import new_state, open_position, process, step_position
from wave.backtest import MAX_HOLD, Market, build_market, simulate_trade

T0 = pd.Timestamp("2024-01-01", tz="UTC")


def bar(i, o, h, l, c):
    return dict(time=T0 + pd.Timedelta(hours=i), open=o, high=h, low=l, close=c)


def pos(d=1, entry=100.0, stop=95.0, tp1=110.0, tp2=120.0, be=False):
    st = new_state("v2", {"hash": "x"}, T0)
    order = dict(setup="S1", dir=d, stop=stop, tp1=tp1, tp2=tp2, invalidation=stop, key="k", trigger_time=str(T0))
    p = open_position(st, "S5" if be else "S1", order, entry, T0, 0.08)
    return p


def run_bars(p, bars):
    ev = []
    for b in bars:
        ev += step_position(p, b)
        if p["remaining"] <= 1e-9:
            break
    return ev


# ---------------------------------------------------------------- fills
def test_stop_first_when_stop_and_tp_in_same_bar():
    p = pos()
    ev = run_bars(p, [bar(0, 100, 115, 90, 100)])
    assert [e["type"] for e in ev] == ["SL"] and abs(p["realized"] - (-0.05 - 2 * paper.SIDE)) < 1e-12


def test_short_stop_first_same_bar():
    p = pos(d=-1, entry=100, stop=105, tp1=90, tp2=80)
    ev = run_bars(p, [bar(0, 100, 106, 89, 100)])
    assert ev[0]["type"] == "SL" and abs(ev[0]["price"] - 105) < 1e-12


def test_tp1_then_tp2():
    p = pos()
    ev = run_bars(p, [bar(0, 100, 104, 99, 103), bar(1, 105, 111, 104, 110), bar(2, 112, 121, 111, 120)])
    assert [e["type"] for e in ev] == ["TP1", "TP2"]
    assert abs(p["realized"] - (0.5 * (0.10 - 2 * paper.SIDE) + 0.5 * (0.20 - 2 * paper.SIDE))) < 1e-12


def test_breakeven_after_tp1_for_s5():
    p = pos(be=True)
    ev = run_bars(p, [bar(0, 100, 111, 99, 110), bar(1, 105, 106, 99, 100)])
    assert [e["type"] for e in ev] == ["TP1", "BE"] and abs(ev[1]["price"] - 100) < 1e-12


def test_after_tp1_stop_first_vs_tp2_same_bar():
    p = pos()
    ev = run_bars(p, [bar(0, 100, 111, 99, 110), bar(1, 110, 125, 94, 100)])
    assert [e["type"] for e in ev] == ["TP1", "SL"]


def test_gap_through_stop_fills_at_open():
    p = pos(d=-1, entry=100, stop=105, tp1=90, tp2=80)
    ev = run_bars(p, [bar(0, 108, 109, 107, 108)])
    assert ev[0]["type"] == "SL" and ev[0]["price"] == 108


def test_time_exit():
    p = pos(stop=50, tp1=200, tp2=300)
    bars = [bar(i, 100, 101, 99, 100) for i in range(MAX_HOLD + 5)]
    ev = run_bars(p, bars)
    assert ev[-1]["type"] == "TIME" and p["bars_held"] == MAX_HOLD + 1


def test_open_position_caps_stop_and_checks_rr():
    st = new_state("v2", {}, T0)
    o = dict(setup="S2", dir=1, stop=80.0, tp1=115.0, tp2=130.0, invalidation=80.0, key="k", trigger_time="t")
    p = open_position(st, "S2", o, 100.0, T0, 0.08)
    assert abs(p["stop"] - 92.0) < 1e-9
    o2 = dict(o, tp2=104.0, tp1=103.0, stop=95.0)
    assert open_position(st, "S2", o2, 100.0, T0, 0.08) is None  # reward to TP2 < 1x risk


def test_ledger_matches_backtest_simulate_trade_on_random_paths():
    rng = np.random.default_rng(3)
    for trial in range(40):
        n = 300
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
        o = np.r_[100, c[:-1]] * np.exp(rng.normal(0, 0.002, n))
        h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.006, n)))
        l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.006, n)))
        idx = pd.date_range(T0, periods=n, freq="h")
        z = np.zeros(n)
        m = Market(pd.DataFrame(dict(open=o, high=h, low=l, close=c), index=idx), o, h, l, c, z, z.astype(int), z,
                   z.astype(int), z * np.nan, z * np.nan)
        d = 1 if trial % 2 == 0 else -1
        e = 5
        stop, tp1, tp2 = o[e] * (1 - d * 0.03), o[e] * (1 + d * 0.03), o[e] * (1 + d * 0.06)
        be = trial % 3 == 0
        ref = simulate_trade(m, e, d, stop, tp1, tp2, be=be)
        st = new_state("v2", {}, T0)
        order = dict(setup="S1", dir=d, stop=stop, tp1=tp1, tp2=tp2, invalidation=stop, key="k", trigger_time="t")
        p = open_position(st, "S5" if be else "S1", order, o[e], idx[e], 0.5)
        run_bars(p, [dict(time=idx[j], open=o[j], high=h[j], low=l[j], close=c[j]) for j in range(e, n)])
        if p["remaining"] > 1e-9:  # simulate_trade closes at the end of data; ledger keeps it open
            continue
        fund_free = ref["pnl"]
        assert abs(p["realized"] - fund_free) < 1e-9, (trial, p["realized"], fund_free)


# ---------------------------------------------------------------- replay / skipped runs
class FakeEngine:
    """Armed long setup with a flat trigger line at 101 (fires on a 1h close above 101)."""

    def __init__(self, h1):
        self.h1 = h1
        h4 = h1.resample("4h").agg({"open": "first", "high": "max", "low": "min", "close": "last"})
        d1 = h1.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last"})
        fund = pd.DataFrame({"rate": pd.Series(dtype=float)}, index=pd.DatetimeIndex([], tz="UTC"))
        self.m = build_market(h1, h4, d1, fund)
        self.P = dict(max_stop=0.08, X=1)

    def armed_at(self, j):
        class C:
            sub = "fake-pattern"
        ln = math.log(101)
        return [dict(setup="S4", dir=1, trig="line", line=((0, ln), (1, ln)), deadline=None, stop=97.0,
                     tp1=106.0, tp2=110.0, key=("S4", 1, 2), consensus=5, count=C())]

    def top_summary(self, j):
        return None


def _h1(prices):
    idx = pd.date_range(T0, periods=len(prices), freq="h")
    c = np.array(prices, float)
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c) + 0.2, low=np.minimum(o, c) - 0.2, close=c, volume=1.0),
                        index=idx)


PRICES = [100] * 10 + [100.5, 101.5, 102, 103, 105, 106.5, 107, 108, 110.5, 109, 108, 107]


def test_skipped_runs_give_same_ledger_as_hourly_runs():
    full = _h1(PRICES)
    # one run after a long outage
    a = new_state("v2", {}, full.index[8])
    process(a, FakeEngine(full))
    # hourly runs
    b = new_state("v2", {}, full.index[8])
    for k in range(10, len(full) + 1):
        eng = FakeEngine(full.iloc[:k])
        process(b, eng)
    strip = lambda s: json.dumps({k: v for k, v in s.items()}, default=str, sort_keys=True)
    assert strip(a) == strip(b)
    trades = a["closed"]
    assert {t["book"] for t in trades} == {"S4", "S5"}
    s4 = [t for t in trades if t["book"] == "S4"][0]
    assert s4["entry"] == full["open"].iloc[12]  # trigger on close of bar 11 -> next open
    assert [e["type"] for e in s4["events"]] == ["TP1", "TP2"]


def test_trigger_fills_at_forming_bar_open():
    full = _h1(PRICES[:12])
    s = new_state("v2", {}, full.index[8])
    process(s, FakeEngine(full), forming_open=(full.index[-1] + pd.Timedelta("1h"), 101.7))
    assert s["books"]["S4"]["open"]["entry"] == 101.7


# ---------------------------------------------------------------- messages
def _state_with_open(verdicts=None):
    full = _h1(PRICES[:14])
    s = new_state("v2", {}, full.index[8])
    process(s, FakeEngine(full))
    s["verdicts"] = verdicts or {"S4": "FAIL", "S5": "FAIL"}
    s["top"] = dict(key="A", line="triangle-contracting(완성) · 다음 상승", consensus_up=5, consensus_down=0)
    return s


def test_no_change_no_message():
    s = _state_with_open()
    assert build_messages(s, copy.deepcopy(s)) == []


def test_new_entry_message_has_fields_and_tag():
    s = _state_with_open()
    prev = copy.deepcopy(s)
    for b in prev["books"].values():
        b["open"] = None
    msgs = build_messages(prev, s)
    entry = [m for m in msgs if "진입" in m["title"] and m["book"] == "S4"][0]
    assert entry["title"].startswith(f"[{TAG}]")
    for word in ("방향: 롱", "진입:", "손절:", "TP1:", "TP2:", "무효화:", "1위 카운팅:", "백테스트 판정:", "불합격"):
        assert word in entry["body"]


def test_pass_verdict_drops_tag():
    s = _state_with_open({"S4": "PASS", "S5": "FAIL"})
    prev = copy.deepcopy(s)
    for b in prev["books"].values():
        b["open"] = None
    msgs = build_messages(prev, s)
    s4 = [m for m in msgs if m["book"] == "S4"][0]
    s5 = [m for m in msgs if m["book"] == "S5"][0]
    assert TAG not in s4["title"] and TAG not in s4["body"] and TAG in s5["title"]


def test_exit_and_top_change_and_invalidation_messages():
    full = _h1(PRICES)
    prev = new_state("v2", {}, full.index[8])
    process(prev, FakeEngine(full.iloc[:14]))
    prev["top"] = dict(key="A", line="old", consensus_up=5, consensus_down=0)
    new = copy.deepcopy(prev)
    process(new, FakeEngine(full))
    new["top"] = dict(key="B", line="new", consensus_up=1, consensus_down=4)
    new["last_invalidated"] = dict(key="A", level=99.0, time=str(full.index[-1]), line="old")
    titles = [m["title"] for m in build_messages(prev, new)]
    assert any("TP2" in t for t in titles) and any("1위 카운팅 변경" in t for t in titles)
    assert any("무효화" in t for t in titles)
    assert all(t.startswith(f"[{TAG}]") for t in titles)


def test_send_ntfy_dry_run_without_env(monkeypatch, capsys):
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    assert send_ntfy(None, "제목", "본문", 3, ["x"]) is False
    assert "[dry-run ntfy]" in capsys.readouterr().out


def test_signals_log_is_append_only(tmp_path):
    from live.run import run
    rng = np.random.default_rng(0)
    n = 24 * 400
    idx = pd.date_range("2023-01-01", periods=n, freq="h", tz="UTC")
    c = 20000 * np.exp(np.cumsum(rng.normal(0, 0.006, n)))
    o = np.r_[c[0], c[:-1]]
    h1 = pd.DataFrame(dict(open=o, high=np.maximum(o, c) * 1.002, low=np.minimum(o, c) * 0.998, close=c, volume=1.0),
                      index=idx)
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    data = dict(h1=h1, h4=h1.resample("4h").agg(agg), d1=h1.resample("1D").agg(agg), source="test")
    now1 = idx[-30] + pd.Timedelta("1h")
    sub = {k: (v[v.index < now1] if k != "source" else v) for k, v in data.items()}
    run("v1", dry_run=True, state_dir=tmp_path, data=sub, now=now1)
    first = (tmp_path / "signals.jsonl").read_text()
    run("v1", dry_run=True, state_dir=tmp_path, data=data, now=idx[-1] + pd.Timedelta("1h"))
    after = (tmp_path / "signals.jsonl").read_text()
    assert after.startswith(first) and len(after.splitlines()) == 2
    led = json.loads((tmp_path / "ledger.json").read_text())
    assert led["last_bar"] == str(idx[-1]) and led["runs"] == 2
