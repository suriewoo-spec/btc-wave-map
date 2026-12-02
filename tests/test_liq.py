"""청산맵: estimate model, clusters, validation, Hyperliquid aggregation, state, UI/ntfy wiring."""
import json

import numpy as np
import pandas as pd

from mapsite.liq import hyper as HL
from mapsite.liq import model as M
from mapsite.liq import state as ST
from mapsite.liq.build import build_liq, top_line
from mapsite.notify_diff import build_messages
from mapsite.render import render_html

T0 = pd.Timestamp("2026-09-01", tz="UTC")


def bars(prices, spread=0.002):
    idx = pd.date_range(T0, periods=len(prices), freq="h")
    p = np.asarray(prices, float)
    return pd.DataFrame({"open": p, "high": p * (1 + spread), "low": p * (1 - spread), "close": p}, index=idx)


def test_new_oi_creates_levels_at_leverage_prices():
    b = bars([100.0] * 5)
    oi = pd.DataFrame({"oi_usd": [1000, 2000, 2000, 2000, 2000], "buy_ratio": [0.5] * 5}, index=b.index)
    r = M.run(b, {"x": oi}, validate=False)
    g = r["grid"]
    # 10x long liq = 100*(1-0.1+0.005) = 90.5, 10x short = 109.5
    assert r["long"][g.idx(np.array([90.5]))[0]] > 0
    assert r["short"][g.idx(np.array([109.5]))[0]] > 0
    # 100x levels (99.5 / 100.5) are 0.5% away, outside the later bars' ±0.2% range -> still alive
    assert r["long"][g.idx(np.array([99.5]))[0]] > 0
    assert r["long"][g.prices > 100].sum() == 0 and r["short"][g.prices < 100].sum() == 0
    # long share 0.5 and weights sum to 1 -> both sides carry ~500 (decayed a little)
    assert 480 < r["long"].sum() <= 500 and 480 < r["short"].sum() <= 500


def test_touch_removes_and_oi_drop_shrinks():
    p = [100.0, 100.0, 100.0, 89.0, 100.0]
    b = bars(p)
    oi = pd.DataFrame({"oi_usd": [1000, 2000, 2000, 2000, 1000], "buy_ratio": [0.6] * 5}, index=b.index)
    r = M.run(b, {"x": oi}, validate=False)
    g = r["grid"]
    assert r["long"][g.prices >= 89.0 * 0.998].sum() == 0  # every long level above the low was liquidated
    assert r["removed_long"][3] > 0
    assert r["short"].sum() < 400 * 0.51 + 1  # 400 short notional halved by the OI drop


def test_clusters_imbalance_and_zone_marking():
    g = M.Grid(50, 200)
    L, S = np.zeros(g.n), np.zeros(g.n)
    S[g.idx(np.array([110.0]))[0]] = 5e8
    S[g.idx(np.array([125.0]))[0]] = 1e8
    L[g.idx(np.array([95.0]))[0]] = 2e8
    res = dict(grid=g, long=L, short=S, price=100.0)
    up = M.clusters(g, S, 100.0, "short")
    dn = M.clusters(g, L, 100.0, "long")
    assert up[0]["low"] <= 110 <= up[0]["high"] and up[0]["usd"] == 5e8 and up[0]["dist_pct"] == 10.0
    assert len(up) == 1  # 125 is beyond ±15%
    assert dn[0]["side"] == "long" and dn[0]["usd_ko"] == "$2.0억"
    im = M.imbalance(res, 100.0)
    assert im[0]["ratio"] == 2.5 and im[1]["ratio"] == 3.0
    zones = dict(zones=[dict(low=109.5, high=110.5), dict(low=80, high=81)], more=[], near=[])
    M.mark_zones(zones, up + dn)
    assert zones["zones"][0]["liq"]["side"] == "short" and "liq" not in zones["zones"][1]


def test_validation_counts_touches_against_actual_spikes():
    n = 24 * 30
    rng = np.random.default_rng(1)
    p = 100 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    b = bars(p, 0.003)
    oi = pd.DataFrame({"oi_usd": 1e9 + np.cumsum(np.abs(rng.normal(0, 1e6, n))), "buy_ratio": 0.5}, index=b.index)
    gl = pd.DataFrame({"long_liq_usd": rng.random(n), "short_liq_usd": rng.random(n)}, index=b.index)
    r = M.run(b, {"x": oi}, gl, days=40)
    v = r["validation"]
    assert v["n_touch"] == v["long"]["n_touch"] + v["short"]["n_touch"] > 0
    assert 0 <= v["n_hit"] <= v["n_touch"] and v["hours"] > 0
    assert v["long"]["base_rate"] is not None


def test_hyperliquid_selection_and_aggregate():
    rows = [dict(ethAddress=f"0x{i}", accountValue=str(i),
                 windowPerformances=[["month", {"vlm": str(1000 - i)}]]) for i in range(10)]
    sel = HL.select_addresses(rows, 4)
    assert sel[:2] == ["0x9", "0x0"] and len(sel) == 4 and len(set(sel)) == 4
    pos = [dict(side="long", liq=57000, usd=10.0), dict(side="long", liq=52000, usd=5.0),
           dict(side="short", liq=66000, usd=7.0), dict(side="short", liq=90000, usd=3.0)]
    a = HL.aggregate(pos, 60000)
    assert a["long_to"] == {"58000": 0, "55000": 10, "50000": 15}
    assert a["short_to"] == {"70000": 7, "95000": 10}
    assert a["n_long"] == 2 and sum(b[1] for b in a["bins"]) == 15


def test_state_roundtrip_and_offline_build(tmp_path):
    b = bars(100 + np.sin(np.arange(24 * 40) / 9) * 3)
    oi = pd.DataFrame({"oi_usd": np.linspace(1e9, 2e9, len(b)), "buy_ratio": 0.55}, index=b.index)
    df = ST.merge_venue(ST.load_oi(tmp_path), "gate", oi)
    df = ST.merge_venue(df, "gate", oi.iloc[-3:])  # upsert: no duplicates
    lq = pd.DataFrame({"long_liq_usd": 1.0, "short_liq_usd": 2.0}, index=b.index)
    now = b.index[-1] + pd.Timedelta("1h")
    ST.save(tmp_path, df, ST.merge_liq(ST.load_liq(tmp_path), lq), now)
    assert len(ST.load_oi(tmp_path)) == len(b)
    assert (tmp_path / "oi_hourly.csv").stat().st_size < 5_000_000
    out = build_liq(b, float(b["close"].iloc[-1]), tmp_path, network=False, now=now)
    assert out["ok"] and out["bins"] and out["venues"][0]["venue"] == "gate"
    assert "추정치" in out["limits"] and "방향 예측" in out["limits"]
    assert top_line(out).startswith("청산맵(추정): 위 숏청산")
    json.dumps(out)


def _liq_fixture():
    return dict(ok=True, asof_utc="2026-12-03 00:00", asof_kst="2026-12-03 09:00", price=60000.0, bin_pct=0.1,
                bins=[[57000.0, 2e8, 0], [62000.0, 0, 3e8]],
                top_above=[dict(side="short", low=61900, high=62100, peak=62000, usd=3e8, usd_ko="$3.0억", dist_pct=3.3)],
                top_below=[dict(side="long", low=56900, high=57100, peak=57000, usd=2e8, usd_ko="$2.0억", dist_pct=-5.0)],
                imbalance=[dict(span_pct=15, above=3e8, below=2e8, above_ko="$3.0억", below_ko="$2.0억", ratio=1.5)],
                validation=None, venues=[], sources=[dict(name="OKX", ok=False, detail="HTTP 451")],
                hl=dict(bins=[[57000.0, 1e6, 0]], n_pos=1, n_long=1, n_short=0, long_usd=1e6, short_usd=0,
                        long_to={"58000": 0}, short_to={"70000": 0}, asof_utc="x", n_addr=500),
                okx_recent=None, method="m", limits="추정치·실제 주문 아님·방향 예측 아님")


def test_render_and_notify_include_liq(tmp_path):
    from mapsite.build import build, local_frames
    data = build(tmp_path, local_frames(), png=False)
    assert data["liq"] is None
    html_none = render_html(data)
    assert "청산맵 표시" in html_none
    data["liq"] = _liq_fixture()
    html = render_html(data)
    assert "청산맵" in html and "liqcv" in html and "하이퍼리퀴드 실제 포지션" in html
    prev = json.loads(json.dumps(data))
    for tf in ("w", "d", "4h", "1h"):
        its = prev["timeframes"][tf]["interpretations"]
        if its:
            its[0]["id"] = "something-else"
    msgs = build_messages(prev, data)
    assert msgs and all("청산맵(추정): 위 숏청산 61,900~62,100 $3.0억" in m["body"] for m in msgs)


def test_clusters_do_not_overlap():
    g = M.Grid(50, 200)
    S = np.zeros(g.n)
    k = g.idx(np.array([110.0]))[0]
    S[k - 12:k + 12] = np.linspace(1, 3, 24) * 1e7
    up = M.clusters(g, S, 100.0, "short")
    rs = sorted((c["low"], c["high"]) for c in up)
    assert all(rs[i][1] < rs[i + 1][0] for i in range(len(rs) - 1))
    assert sum(c["usd"] for c in up) <= S.sum() + 1  # no bin counted twice
