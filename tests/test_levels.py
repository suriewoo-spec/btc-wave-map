"""파동 지도: Fibonacci table and 목표 구간 clustering (mapsite/levels.py)."""
import math

import pytest

from mapsite import levels as L
from mapsite.notify_diff import build_messages


def pt(label, t, price):
    return dict(label=label, t=t, time_kst=str(t), price=price)


def it_(points, next_dir=-1, complete=True, targets=(), inv=None, rank=1, iid="x"):
    return dict(id=iid, rank=rank, next_dir=next_dir, complete=complete, view="하락 해석" if next_dir < 0 else "상승 해석",
                points=points, targets=list(targets), name_ko="테스트",
                invalidation=dict(price=inv if inv is not None else max(p["price"] for p in points), broken_now=False))


def tgt(name, price, unrealistic=False):
    return dict(name=name, price=price, method=name, unrealistic=unrealistic)


# weekly-like: 2017 low, 2017 top, 2018 low, 2021 top, 2022 low, 2025 top, then 80k / 98k
W1 = it_([pt("0", 1, 751.0), pt("A", 2, 19666.0), pt("B", 3, 3122.0), pt("C", 6, 126272.0)])
W2 = it_([pt("0", 1, 751.0), pt("1", 2, 19666.0), pt("2", 3, 3122.0), pt("3", 4, 69000.0),
          pt("4", 5, 15479.0), pt("5", 6, 126272.0)], rank=2)
W3 = it_([pt("0", 6, 126272.0), pt("1", 7, 80537.0), pt("2", 8, 97939.0), pt("3?", 9, 55081.0)],
         complete=False, rank=3)
CANDLES = [dict(t=t, h=p * 1.01, l=p * 0.99) for t, p in [(6, 126272.0), (7, 80537.0), (8, 97939.0), (9, 55081.0)]]


def test_swing_anchor_stops_at_degree_low():
    piv = L.pivot_union([W1, W2, W3])
    assert (9, 55081.0) not in piv  # unconfirmed '?' point left out
    assert L.swing_anchor(piv, 6, 126272.0, +1) == (5, 15479.0)
    # a pivot above the top stops the walk: daily-like 0..5 ends below an earlier top
    assert L.swing_anchor([(1, 25.0), (2, 126.0), (3, 57.7), (4, 87.4)], 4, 87.4, +1) == (3, 57.7)
    # mirrored (swing ends on a bottom)
    assert L.swing_anchor([(1, 10.0), (2, 2.0), (3, 8.0), (4, 5.0), (5, 1.0)], 5, 1.0, -1) == (3, 8.0)


def test_fib_table_retracements_lin_log_and_passed():
    f = L.fib_table([W1, W2, W3], CANDLES, 59643.0)
    assert f["start"]["price"] == 15479.0 and f["end"]["price"] == 126272.0
    r = {x["ratio"]: x for x in f["rows"] if x["kind"] == "retr"}
    assert [x for x in L.RETR] == sorted(r)
    assert r[0.5]["lin"] == pytest.approx((15479 + 126272) / 2, abs=0.1)
    assert r[0.5]["log"] == pytest.approx(math.sqrt(15479 * 126272), abs=0.1)
    assert r[0.382]["log"] == pytest.approx(math.exp(math.log(126272) - 0.382 * math.log(126272 / 15479)), abs=0.1)
    # lowest low since the top = 55081*0.99 -> lin 61.8% (57.8k) passed, log 50% (44.2k) not
    assert r[0.618]["lin_passed"] and r[0.382]["log_passed"] and not r[0.5]["log_passed"]


def test_fib_extensions_from_first_wave():
    f = L.fib_table([W1, W2, W3], CANDLES, 59643.0)
    assert f["first_wave"] == dict(t1=7, p1=80537.0, tb=8, pb=97939.0)
    e = {x["ratio"]: x for x in f["rows"] if x["kind"] == "ext"}
    assert e[1.0]["lin"] == pytest.approx(97939 - (126272 - 80537), abs=0.1)
    assert e[1.618]["log"] == pytest.approx(97939 * (80537 / 126272) ** 1.618, abs=0.1)  # = engine w3=1.618 w1
    assert e[1.0]["log_passed"] and not e[1.618]["log_passed"]


def test_fib_table_without_first_wave_and_up_view():
    up = it_([pt("0", 1, 100.0), pt("A", 2, 50.0), pt("B", 3, 80.0), pt("C", 4, 40.0)], next_dir=+1)
    f = L.fib_table([up], [], 45.0)
    assert f["first_wave"] is None and not [x for x in f["rows"] if x["kind"] == "ext"]
    assert f["start"]["price"] == 100.0 and f["end"]["price"] == 40.0  # whole pattern 100 -> 40, levels above
    r = {x["ratio"]: x for x in f["rows"]}
    assert r[0.5]["lin"] == 70.0 and r[0.5]["log"] == pytest.approx(math.sqrt(4000), abs=0.1)
    assert not r[0.236]["lin_passed"]
    assert L.fib_table([], [], 1.0) is None


def test_fib_main_swing_is_whole_pattern_with_secondary_last_leg():
    # daily-like terminal: 0=24,920 .. 3=126,272 (extreme) .. 4=57,735, 5=87,374 (end)
    d = it_([pt("0", 1, 24920.0), pt("1", 2, 73794.0), pt("2", 3, 49577.0), pt("3", 4, 126272.0),
             pt("4", 5, 57735.0), pt("5", 6, 87374.0)])
    f = L.fib_table([d], [dict(t=6, h=87374.0, l=55081.0)], 59643.0)
    assert (f["start"]["price"], f["end"]["price"]) == (24920.0, 126272.0)
    r = {x["ratio"]: x for x in f["rows"] if x["kind"] == "retr"}
    assert r[0.5]["log"] == pytest.approx(math.sqrt(24920 * 126272), abs=0.1) and r[0.5]["log_passed"]  # low 55,081 < 56,095
    assert f["first_wave"] == dict(t1=5, p1=57735.0, tb=6, pb=87374.0)  # leg after the extreme
    sec = f["secondary"]
    assert (sec["start"]["price"], sec["end"]["price"]) == (57735.0, 87374.0)
    assert all(x["log_passed"] for x in sec["rows"])
    # weekly: log 50% of 751 -> 126,272 is unrealistic -> degree low 15,479 (tested above) and no secondary
    assert L.fib_table([W1, W2, W3], CANDLES, 59643.0)["secondary"] is None


def test_identical_pivots_across_timeframes_count_once():
    a4 = it_([pt("0", 1, 57209.0), pt("C", 2, 61428.0)], targets=[tgt("61.8% retr", 55000.0)], inv=61428.0)
    a1 = it_([pt("0", 7, 57209.0), pt("C", 9, 61428.0)], targets=[tgt("61.8% retr", 55000.0)], inv=61428.0)
    dd = it_([pt("0", 1, 20000.0), pt("C", 2, 90000.0)], targets=[tgt("50% retr", 54500.0)], inv=90000.0)
    tfs = {"4h": dict(interpretations=[a4]), "1h": dict(interpretations=[a1]), "d": dict(interpretations=[dd]),
           "w": dict(interpretations=[])}
    g = L.tf_groups(tfs)
    assert g["4h"] == g["1h"] != g["d"]
    lv = L.collect_levels(tfs, 60000.0, -1)
    same = [x for x in lv if x["price"] == 55000.0]
    assert len(same) == 1 and same[0]["tfs"] == ["4h", "1h"] and same[0]["text"].startswith("4시간·1시간 ")
    z = L.build_zones(tfs, 60000.0)
    top = z["zones"][0]
    assert top["n_tf"] == 2 and top["weight"] == 3.0  # 일봉 2 + (4시간·1시간 group) 1, not 3.5
    assert top["n_src"] == 2 and top["n_methods"] == 2


def test_weighted_ranking_and_near_price_zones():
    lv = [dict(price=p, tf=tf, kind="target", method=m, text=f"{tf} {m}") for p, tf, m in
          [(59500.0, "w", "a"), (59600.0, "d", "b"),     # within 1.5% of 60,000 -> near, not a target
           (50000.0, "4h", "c"), (50100.0, "1h", "d"), (50200.0, "4h", "e"),  # 1.5 weight, 3 methods
           (40000.0, "w", "f")]]                         # weight 3 beats them
    zs = L.rank_clusters(L.cluster(lv), 60000.0)
    assert [z["low"] for z in zs] == [59500.0, 40000.0, 50000.0]
    assert zs[2]["weight"] == 1.5 and zs[2]["n_methods"] == 3
    assert zs[0]["near_pct"] < 1.5


def test_cluster_span_and_ranking():
    lv = [dict(price=p, tf=tf, kind="target", text=f"{tf}{p}") for p, tf in
          [(100.0, "d"), (102.0, "w"), (102.6, "4h"), (110.0, "d"), (111.0, "d"), (111.5, "d"), (130.0, "1h")]]
    cs = L.cluster(lv)
    assert [len(c) for c in cs] == [2, 1, 3, 1]  # 102.6 is >2.5% above 100 -> new cluster
    for c in cs:
        assert c[-1]["price"] <= c[0]["price"] * 1.025
    zs = L.rank_clusters(cs, 120.0)
    assert (zs[0]["low"], zs[0]["high"], zs[0]["n_tf"], zs[0]["weight"]) == (100.0, 102.0, 2, 5.0)
    assert zs[1]["n_src"] == 3 and zs[1]["tfs"] == ["d"] and zs[1]["n_methods"] == 3
    assert zs[0]["dist_pct"] == pytest.approx((101 / 120 - 1) * 100, abs=0.05)


def test_build_zones_direction_filters_and_invalidation():
    price = 60000.0
    d1 = it_([pt("0", 1, 25000.0), pt("5", 2, 87000.0)], targets=[tgt("50% retr", 46662.0)], inv=87000.0, iid="d1")
    d2 = it_([pt("0", 1, 30000.0), pt("E", 2, 87000.0)], targets=[tgt("1.0 widest", 39611.0), tgt("x", 70000.0)],
             inv=87000.0, rank=2, iid="d2")
    w1 = it_([pt("0", 1, 15000.0), pt("C", 2, 126000.0)], targets=[tgt("w3=1.618 w1", 47309.0), tgt("start", 751.0, True)],
             inv=126000.0, iid="w1")
    h1 = it_([pt("0", 1, 57000.0), pt("C", 2, 61400.0)], targets=[tgt("61.8% retr", 58786.0)], inv=61400.0, iid="h1")
    h2 = it_([pt("0", 1, 81000.0), pt("E", 2, 58000.0)], next_dir=+1, targets=[tgt("0.618 widest", 73914.0)],
             inv=58000.0, rank=2, iid="h2")
    tfs = {"w": dict(interpretations=[w1]), "d": dict(interpretations=[d1, d2]), "1h": dict(interpretations=[h1, h2]),
           "4h": dict(interpretations=[])}
    z = L.build_zones(tfs, price)
    assert z["direction"] == -1
    srcs = [s["price"] for zz in z["zones"] + z["more"] for s in zz["sources"]]
    assert 70000.0 not in srcs and 751.0 not in srcs and 73914.0 not in srcs  # behind / unrealistic / other view
    top = z["zones"][0]
    assert (top["low"], top["high"], top["tfs"]) == (46662.0, 47309.0, ["w", "d"])
    assert z["near"] == []  # 58,786 is 2% below 60,000 -> still a target zone
    inv = z["invalidation"]
    assert inv["price"] == 61400.0 and inv["tfs"] == ["1h"] and inv["total"] == 4
    assert inv["majority_price"] == 87000.0 and "대부분 무효" in inv["text"]
    lines = L.zone_lines(z)
    assert lines[-1] == L.ZONE_NOTE and "46,662~47,309" in lines[1]


def test_notify_change_carries_zones():
    def site(iid, zones=None):
        it = dict(id=iid, name_ko=iid, view="하락 해석", score=90, target=None,
                  invalidation=dict(price=200.0), points=[])
        return dict(price=100.0, asof_unix=1000, asof_kst="k", zones=zones,
                    timeframes={"d": dict(interpretations=[it]), "1h": dict(candles=[])})
    z = dict(view="하락 해석", zones=[dict(low=90.0, high=91.0, dist_pct=-9.5, sources=[dict(text="일봉 A", price=90.0)])],
             invalidation=None)
    m = build_messages(site("a"), site("b", z))
    assert len(m) == 1 and "목표 구간" in m[0]["body"] and L.ZONE_NOTE in m[0]["body"]
    assert "목표 구간" not in "".join(x["body"] for x in build_messages(site("a"), site("a", z)))
