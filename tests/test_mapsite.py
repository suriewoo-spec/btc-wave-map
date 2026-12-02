"""파동 지도: interpretation grouping, notify diff, grader, HTML build."""
import copy
import json
import math

import pandas as pd

from mapsite import explain as X
from mapsite import grader as G
from mapsite.interp import group_counts, interpretations
from mapsite.notify_diff import build_messages, send, touched_first
from wave.counter import Count, _annotate

T = pd.date_range("2026-01-01", periods=60, freq="D", tz="UTC")


def mk(kind, sub, idx, prices, score, live=False, level=0, notes=None):
    lp = [math.log(p) for p in prices]
    c = Count(kind, sub, level, list(idx), lp, live, score, 1 if lp[1] > lp[0] else -1, notes=notes or [])
    _annotate(c)
    return c


# ------------------------------------------------------------------ grouping
def test_same_pivots_different_start_are_one_interpretation():
    a = mk("triangle-c", "triangle-contracting", [0, 10, 20, 30, 40, 50], [100, 200, 130, 180, 140, 170], 103)
    b = mk("triangle-c", "triangle-contracting", [5, 10, 20, 30, 40, 50], [105, 200, 130, 180, 140, 170], 100, level=1)
    c = mk("zigzag", "zigzag-normal", [30, 40, 50, 55], [180, 140, 170, 120], 101)
    groups = group_counts([a, c, b], T)
    assert len(groups) == 2
    assert [len(m) for _, m in groups] == [2, 1]
    assert groups[0][1][0] is a  # best score first, representative = best member
    its, reps = interpretations([a, c, b], T, "d", 150.0)
    assert its[0]["n_counts"] == 2 and len(its[0]["alt_starts"]) == 1
    assert its[0]["points"][1]["label"] == "A" and its[0]["points"][0]["price"] == 100.0
    assert its[1]["family"] == "zigzag" and reps[0] is a
    assert its[0]["id"] != its[1]["id"]


def test_different_family_same_points_stay_separate():
    a = mk("triangle-c", "triangle-contracting", [0, 10, 20, 30, 40, 50], [100, 200, 130, 180, 140, 170], 103)
    t = mk("terminal", "terminal-contracting", [0, 10, 20, 30, 40, 50], [100, 200, 130, 180, 140, 170], 102)
    assert len(group_counts([a, t], T)) == 2


def test_live_id_ignores_moving_extreme():
    a = mk("zigzag", "zigzag-partial", [0, 10, 20, 25], [200, 150, 180, 140], 95, live=True)
    b = mk("zigzag", "zigzag-partial", [0, 10, 20, 27], [200, 150, 180, 130], 95, live=True)
    ia = interpretations([a], T, "d", 140)[0][0]["id"]
    ib = interpretations([b], T, "d", 130)[0][0]["id"]
    assert ia == ib


def test_primary_target_is_ahead_and_methods_are_korean():
    c = mk("zigzag", "zigzag-normal", [0, 10, 20, 30], [200, 150, 180, 120], 100)  # done, next up
    it = interpretations([c], T, "d", 125.0)[0][0]
    assert it["next_dir"] == 1 and it["view"] == "상승 해석"
    assert it["target"]["price"] > 125
    assert "되돌림" in it["target"]["method"]
    assert it["invalidation"]["price"] == 120.0 and "아래로" in it["invalidation"]["meaning"]
    assert any("ZZ-1" in r for r in it["rules"])


def test_note_translation():
    assert "AMB-7" in X.translate_note("T(b)<T(a) with b>61.8% (AMB-7 penalty)")
    assert "하위 구조" in X.translate_note("leg2 leans :5 (needs :3)")
    assert X.pattern_names("flat-partial")[0].endswith("진행 중")
    assert "0.618" in X.target_method("0.618 widest")


# ------------------------------------------------------------------ grader
def bars(rows, start="2026-02-01"):
    idx = pd.date_range(start, periods=len(rows), freq="h", tz="UTC")
    return pd.DataFrame(rows, columns=["high", "low"], index=idx)


def pred(target=110.0, inv=95.0, start="2026-02-01 00:00:00+00:00"):
    return dict(tf="d", start_utc=start, price=100.0, id="x", family="zigzag", target=target, invalidation=inv)


def test_grader_target_first_invalid_first_same_bar_and_open():
    assert G.grade_one(pred(), bars([(105, 98), (111, 99), (101, 90)]))["outcome"] == "target"
    assert G.grade_one(pred(), bars([(105, 94), (111, 99)]))["outcome"] == "invalid"
    assert G.grade_one(pred(), bars([(112, 94)]))["outcome"] == "invalid"  # conservative
    assert G.grade_one(pred(), bars([(105, 97)]))["outcome"] == "open"
    # short-side prediction: target below, invalidation above
    assert G.grade_one(pred(90.0, 104.0), bars([(103, 95), (101, 89)]))["outcome"] == "target"
    # bars before the record time are ignored
    assert G.grade_one(pred(start="2026-02-01 02:00:00+00:00"), bars([(120, 99), (99, 80), (105, 97)]))["outcome"] == "open"


def test_history_predictions_and_tables(tmp_path):
    p = tmp_path / "history.jsonl"
    e1 = dict(asof_utc="2026-02-01 00:00:00+00:00", price=100.0,
              tops={"d": dict(id="a", family="zigzag", pattern="z", name_ko="z", next_dir=1, target=110.0,
                              invalidation=95.0, score=100)})
    assert G.append_history(p, e1) and not G.append_history(p, e1)  # same asof not duplicated
    e2 = copy.deepcopy(e1); e2["asof_utc"] = "2026-02-01 01:00:00+00:00"
    G.append_history(p, e2)  # same id -> no new prediction
    e3 = copy.deepcopy(e1); e3["asof_utc"] = "2026-02-01 02:00:00+00:00"; e3["tops"]["d"]["id"] = "b"
    e3["tops"]["d"]["family"] = "flat"
    G.append_history(p, e3)
    h = G.read_history(p)
    assert len(h) == 3 and len(G.predictions(h)) == 2
    g = G.grade(h, bars([(111, 99), (101, 99), (100, 94), (100, 99)]))
    tf = g["by_tf"][0]
    assert tf["n"] == 2 and tf["target"] == 1 and tf["invalid"] == 1 and tf["hit_rate"] == 50.0
    assert {r["key"] for r in g["by_pattern"]} == {"zigzag", "flat"}


# ------------------------------------------------------------------ notify diff
def site(price, asof_unix, tops, candles=()):
    tfs = {tf: dict(interpretations=[], candles=[]) for tf in ("w", "d", "4h", "1h")}
    for tf, it in tops.items():
        tfs[tf]["interpretations"] = [it]
    tfs["1h"]["candles"] = list(candles)
    return dict(price=price, asof_unix=asof_unix, asof_kst="2026-02-01 09:00", timeframes=tfs)


def interp(id_, tgt=110.0, inv=95.0, name="지그재그"):
    return dict(id=id_, name_ko=name, view="상승 해석", score=100.0, target=dict(price=tgt, method="m"),
                invalidation=dict(price=inv))


def test_notify_only_on_change():
    prev = site(100, 1000, {"d": interp("a")})
    same = site(101, 2000, {"d": interp("a")}, [dict(t=1500, h=102, l=99)])
    assert build_messages(prev, same) == []
    assert build_messages(None, same) == []


def test_notify_top_change_invalid_target_and_attachment():
    prev = site(100, 1000, {"d": interp("a"), "4h": interp("c"), "1h": interp("e")})
    new = site(96, 5000, {"d": interp("b", name="플랫"), "4h": interp("c"), "1h": interp("e", tgt=120)},
               [dict(t=500, h=200, l=1), dict(t=1000, h=103, l=94)])
    msgs = build_messages(prev, new, "https://x.example/site/")
    by = {m["tf"]: m for m in msgs}
    assert set(by) == {"d", "4h", "1h"}
    assert "무효화" in by["d"]["title"] and "1위 해석 변경" in by["d"]["title"]
    assert "새 1위: 플랫" in by["d"]["body"]
    assert by["d"]["attach"] == "https://x.example/site/img/d.png"
    assert X.DISCLAIMER in by["4h"]["body"]
    assert build_messages(prev, new, None)[0].get("attach") is None
    hit = site(111, 5000, {"d": interp("a")}, [dict(t=1200, h=111, l=100)])
    m = build_messages(site(100, 1000, {"d": interp("a")}), hit)
    assert len(m) == 1 and "목표 도달" in m[0]["title"]


def test_touched_first_and_dry_run(capsys, monkeypatch):
    assert touched_first([dict(h=111, l=94)], 100, 110, 95) == "invalid"
    assert touched_first([dict(h=111, l=99)], 100, 110, 95) == "target"
    assert touched_first([dict(h=105, l=99)], 100, 110, 95) is None
    monkeypatch.setenv("NTFY_TOPIC", "should-not-be-used")
    assert send(dict(title="t", body="b", priority=3, tags=[]), "topic", really=False) is False
    assert "[dry-run ntfy]" in capsys.readouterr().out


# ------------------------------------------------------------------ build
def test_build_local_html(tmp_path):
    from mapsite.build import build, local_frames
    data = build(tmp_path, local_frames(), png=False)
    html = (tmp_path / "index.html").read_text()
    assert "lightweight-charts@4.1.3" in html and X.DISCLAIMER in html and 'id="wave-data"' in html
    js = json.loads((tmp_path / "data.json").read_text())
    assert set(js["timeframes"]) == {"w", "d", "4h", "1h"}
    for tf, v in js["timeframes"].items():
        assert v["candles"] and v["interpretations"], tf
        it = v["interpretations"][0]
        assert it["points"] == sorted(it["points"], key=lambda p: p["t"])
    assert "충돌" in data["summary"]["line"] or "일치" in data["summary"]["line"]
    assert "목표 구간" in html and "피보나치 표시" in html and "zones" in js
    assert any(v["fib"] for v in js["timeframes"].values())
    assert len(G.read_history(tmp_path / "history.jsonl")) == 1
    build(tmp_path, local_frames(), png=False)  # same asof -> not appended twice
    assert len(G.read_history(tmp_path / "history.jsonl")) == 1
    assert "</script" not in json.dumps(js, ensure_ascii=False).replace("<\\/", "")


def test_target_distance_guard():
    from mapsite.interp import is_unrealistic, primary_target
    assert is_unrealistic(530, 59_574) and is_unrealistic(110_000, 60_000)
    assert not is_unrealistic(46_662, 59_574)
    # complete up-impulse from $2: log retracement targets are absurd -> greyed, no primary target
    c = mk("zigzag", "zigzag-normal", [0, 10, 20, 30], [120000, 2, 60000, 2.5], 100)
    it = interpretations([c], T, "w", 60000.0)[0][0]
    assert all(t["unrealistic"] for t in it["targets"] if abs(t["price"] / 60000 - 1) > 0.7)
    assert it["target"] is None or not it["target"]["unrealistic"]
    ts = [dict(name="a", price=500.0, unrealistic=True), dict(name="b", price=50000.0, unrealistic=False)]
    assert primary_target(ts, -1, 60000.0)["price"] == 50000.0


def test_png_labels_merged_for_shared_pivots():
    from mapsite.build import merged_labels
    a = mk("triangle-c", "triangle-contracting", [0, 10, 20, 30, 40, 50], [100, 200, 130, 180, 140, 170], 103)
    t = mk("terminal", "terminal-contracting", [0, 10, 20, 30, 40, 50], [100, 200, 130, 180, 140, 170], 102)
    m = merged_labels([a, t])
    assert len(m) == 6 and m[(50, 170.0)] == ["E", "5"]
