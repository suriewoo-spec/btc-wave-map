"""파동 지도 builder: fetch latest BTC data, count waves per timeframe (weekly, daily, 4h, 1h) with
the v2 counter (v3 frozen base/N), group counts into interpretations, write the static site:

  docs/index.html      page (data embedded, so it also opens from file://)
  docs/data.json       everything the page shows (also read by notify_diff)
  docs/img/{w,d,4h,1h}.png  labelled snapshots (ntfy attachment / video)
  docs/history.jsonl   append-only #1 interpretation per run (채점 기록)

Information only. No entries, no stops, no orders.

usage: python -m mapsite.build [--out docs] [--local] [--source auto|binance|bitstamp] [--no-png]
  --local : use the frozen research data in data/ (offline; for tests and demos)
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd

from wave.counter_v2 import counter_for
from wave.v3.data import OHLCV, closed_only, resample

from . import explain as X
from . import grader as G
from . import levels as L
from .interp import KST, interpretations
from .render import render_html

ROOT = Path(__file__).resolve().parents[1]
TF_KO = {"w": "주봉", "d": "일봉", "4h": "4시간", "1h": "1시간"}
TF_FRAME = {"w": "w1", "d": "d1", "4h": "h4", "1h": "h1"}
MIN_BARS = {"w": 10_000, "d": 420, "4h": 360, "1h": 360}
MAX_BARS = {"w": 10_000, "d": 2_200, "4h": 2_000, "1h": 2_000}
H1_DAYS = 150
WEEKLY_FROM = pd.Timestamp("2017-01-01", tz="UTC")
K_RANKED = 40

BACKTESTS = [
    dict(name="v1 (4시간·일봉 셋업 S1~S5)", file="report/backtest_report.md",
         result="TEST 2023-01~2026-12: 셋업 6개 모두 불합격 (가장 나은 S5도 PF 1.20, 랜덤 대비 67번째)"),
    dict(name="v2 (하위 파동 검증 추가)", file="report/v2_report.md",
         result="홀드아웃 2014~2019에서 S4 삼각형 돌파만 통과, 같은 S4가 2023 이후 PF 1.01·랜덤 54번째로 불합격 → 우위 사라짐"),
    dict(name="v3 (주봉→일봉→4시간→1시간 중첩)", file="report/v3_report.md",
         result="BTC 워크포워드 2017~2026 불합격 (PF 1.26, 최대낙폭 80%, DSR 0.59), 알트 6개도 불합격"),
    dict(name="dw (주봉·일봉만, 넓은 손절·장기 보유)", file="report/dw_report.md",
         result="4개 변형 모두 불합격 (랜덤 95퍼센타일 미달, 낙폭 60~87%)"),
]


def _params():
    p = ROOT / "report" / "v3_frozen_params.json"
    js = json.loads(p.read_text()) if p.exists() else {}
    return dict(base=float(js.get("base", 2.0)), N=int(js.get("N", 13)), hash=js.get("hash", "unfrozen"))


# ------------------------------------------------------------------ data
def fetch_frames(source="auto") -> dict:
    """Latest closed bars. 1h/4h: Binance USDT-M (Bitstamp spot if Binance blocks this machine);
    daily: Bitstamp BTC/USD since 2011; weekly: daily resampled (weeks start Monday 00:00 UTC)."""
    from live import fetch as F
    now = pd.Timestamp.now(tz="UTC")
    src = None
    if source in ("auto", "binance"):
        try:
            h4 = F._binance("4h", start_ms=int(F.START_4H.timestamp() * 1000))
            h1 = F._binance("1h", start_ms=int((now - pd.Timedelta(days=H1_DAYS)).timestamp() * 1000))
            src = "Binance BTCUSDT 무기한"
        except F.Blocked:
            if source == "binance":
                raise
    if src is None:
        h4 = F._bitstamp(14400, start=F.START_4H)
        h1 = F._bitstamp(3600, n_last=H1_DAYS * 24)
        src = "Bitstamp BTC/USD 현물 (Binance 접속 차단)"
    d1 = F._bitstamp(86400, start=pd.Timestamp("2011-08-01", tz="UTC"))
    h1 = h1[h1["close_time"] <= now][OHLCV]
    h4 = h4[h4["close_time"] <= now][OHLCV]
    d1 = d1[d1["close_time"] <= now][OHLCV]
    asof = h1.index[-1] + pd.Timedelta("1h")
    w1 = closed_only(resample(d1, "1W"), pd.Timedelta("7D"), asof)
    return dict(h1=h1, h4=h4, d1=d1, w1=w1, asof=asof,
                source=f"1시간·4시간: {src} · 일봉·주봉: Bitstamp BTC/USD 현물")


def local_frames(asof=None) -> dict:
    from wave.v3.data import btc_frames
    fr = btc_frames(pd.Timestamp(asof) if asof else None)
    a = fr["h1"].index[-1] + pd.Timedelta("1h")
    return dict(h1=fr["h1"], h4=fr["h4"], d1=fr["d1"], w1=fr["w1"], asof=a,
                source="로컬 연구용 고정 데이터 (data/, Binance 무기한 + Bitstamp 일봉)")


# ------------------------------------------------------------------ helpers
def _kst(t: pd.Timestamp) -> str:
    return t.tz_convert(KST).strftime("%Y-%m-%d %H:%M")


def candles_for(df: pd.DataFrame, tf: str, first_bar: int) -> list[dict]:
    n = len(df)
    start = max(0, min(n - MIN_BARS[tf], first_bar - 25))
    start = max(start, n - MAX_BARS[tf])
    sub = df.iloc[start:]
    ts = (sub.index - pd.Timestamp(0, tz="UTC")) // pd.Timedelta("1s")
    out = []
    for t, o, h, l, c in zip(ts, sub["open"].values, sub["high"].values, sub["low"].values, sub["close"].values):
        out.append(dict(t=int(t), o=round(float(o), 1), h=round(float(h), 1), l=round(float(l), 1),
                        c=round(float(c), 1)))
    return out


def summary_line(tops: dict) -> dict:
    views = {tf: (it[0]["view"] if it else None) for tf, it in tops.items()}
    groups: dict[str, list] = {}
    for tf in ("4h", "1h", "d", "w"):
        v = views.get(tf)
        if v:
            groups.setdefault(v, []).append(TF_KO[tf])
    parts = [f"{'·'.join(tfs)}: {v}" for v, tfs in groups.items()]
    conflict = len(groups) > 1
    line = " / ".join(parts) + (" — 충돌" if conflict else " — 일치") if parts else "해석 없음"
    return dict(line=line, conflict=conflict, views=views)


def merged_labels(reps) -> dict:
    """{(bar, rounded price): [labels in rank order]} so interpretations sharing a pivot get ONE
    label like '5·E' instead of overlapping texts."""
    import math
    out: dict = {}
    for c in reps:
        for lab, b, lp in zip(c.labels, c.idx, c.logp):
            key = (int(b), round(math.exp(lp), 1))
            if lab not in out.setdefault(key, []):
                out[key].append(lab)
    return out


def _merge_labels(ax, df, reps):
    from wave.chart import COLORS
    for t in list(ax.texts):  # wave labels drawn by draw_counts are the bold size-9 annotations
        if t.get_fontweight() in ("bold", 700) and t.get_fontsize() == 9:
            t.remove()
    first_col = {}
    for i, c in enumerate(reps):
        for b in c.idx:
            first_col.setdefault(int(b), COLORS[i % len(COLORS)])
    pts = merged_labels(reps)
    keys = sorted(pts)
    for j, (b, p) in enumerate(keys):
        nb = [q for (bb, q) in keys if bb != b]
        prev = [q for (bb, q) in keys if bb < b]
        up = (p >= prev[-1]) if prev else (not nb or p >= nb[0])
        ax.annotate("·".join(pts[(b, p)]), (df.index[b], p), xytext=(0, 8 if up else -14),
                    textcoords="offset points", ha="center", fontsize=9, fontweight="bold",
                    color=first_col.get(b, "black"))


def draw_png(df, reps, tf, asof_kst, path: Path):
    import matplotlib.pyplot as plt

    from wave.chart import draw_counts, set_korean_font
    set_korean_font()
    k = len(df) - 1
    first = min([c.idx[0] for c in reps[:3]] or [k - 200])
    before = min(max(k - first + 15, 150), 1800)
    fig, ax = plt.subplots(figsize=(8, 9))
    draw_counts(ax, df, k, reps, before=before, ncount=3,
                title=f"BTC {TF_KO[tf]} · 상위 해석 {min(3, len(reps))}개 · {asof_kst} KST")
    _merge_labels(ax, df, reps[:3])
    import matplotlib.dates as mdates
    loc = mdates.AutoDateLocator(minticks=3, maxticks=6)
    ax.xaxis.set_major_locator(loc)
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc))
    fig.text(0.5, 0.01, X.DISCLAIMER, ha="center", fontsize=9, color="#b91c1c")
    fig.tight_layout(rect=(0, 0.025, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=140)
    plt.close(fig)


# ------------------------------------------------------------------ main build
def build(out: Path, frames: dict, png=True, now_utc=None, liq_state: Path | None = None,
          liq_network: bool = True) -> dict:
    P = _params()
    asof = frames["asof"]
    price = float(frames["h1"]["close"].iloc[-1])
    asof_kst = _kst(asof)
    tfs, reps_all = {}, {}
    for tf in ("w", "d", "4h", "1h"):
        df = frames[TF_FRAME[tf]]
        if tf == "w":  # weekly degree: no 2011-era $2 pivots (made log-retracement targets meaningless)
            df = df[df.index >= WEEKLY_FROM]
        cv = counter_for(df, P["base"])
        _, ranked = cv.top_counts(len(df) - 1, N=P["N"], K=K_RANKED)
        its, reps = interpretations(ranked[:K_RANKED], df.index, tf, price)
        reps_all[tf] = reps
        first = min([c.idx[0] for c in reps] or [len(df) - 1])
        tfs[tf] = dict(name=TF_KO[tf], n_bars=len(df), last_bar_utc=str(df.index[-1]),
                       candles=candles_for(df, tf, first), interpretations=its,
                       img=f"img/{tf}.png", log_scale=tf in ("w", "d"))
        tfs[tf]["fib"] = L.fib_table(its, tfs[tf]["candles"], price)
        if png:
            draw_png(df, reps, tf, asof_kst, out / "img" / f"{tf}.png")
    zones = L.build_zones(tfs, price)
    liq = None
    if liq_state is not None:
        try:
            from .liq.build import build_liq
            liq = build_liq(frames["h1"], price, Path(liq_state), zones=zones, network=liq_network)
        except Exception as e:  # noqa: BLE001 - the wave map must still build
            liq = dict(ok=False, error=f"{type(e).__name__}: {e}"[:200], sources=[])
            print(f"[liq] build failed: {liq['error']}")
    data = dict(
        title="파동 지도 · BTC", disclaimer=X.DISCLAIMER,
        generated_utc=str((now_utc or pd.Timestamp.now(tz="UTC")).floor("s")),
        asof_utc=str(asof), asof_unix=int(asof.timestamp()), asof_kst=asof_kst,
        price=round(price, 1), source=frames["source"],
        engine=f"v2 카운터 · 기준 ATR 배수 {P['base']} · 피벗 {P['N']}개 · 상위 {K_RANKED}개 카운트를 꼭짓점 기준으로 묶음 (파라미터 {P['hash']})",
        summary=summary_line({tf: v["interpretations"] for tf, v in tfs.items()}),
        zones=zones, liq=liq, timeframes=tfs, backtests=BACKTESTS,
    )
    hist_path = out / "history.jsonl"
    G.append_history(hist_path, G.history_entry(data))
    data["grading"] = G.grade(G.read_history(hist_path), G.grading_bars(frames["h1"], frames["h4"]))
    out.mkdir(parents=True, exist_ok=True)
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    (out / "index.html").write_text(render_html(data))
    return data


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs"))
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--asof", default=None, help="with --local: frozen time (default data/asof.json)")
    ap.add_argument("--source", default="auto")
    ap.add_argument("--no-png", action="store_true")
    ap.add_argument("--no-liq", action="store_true", help="skip the 청산맵 (default: on unless --local)")
    ap.add_argument("--liq-state", default=None, help="rolling state dir (default: <out>/liq_state)")
    a = ap.parse_args(argv)
    t0 = time.time()
    frames = local_frames(a.asof) if a.local else fetch_frames(a.source)
    liq_state = None if (a.no_liq or a.local) else Path(a.liq_state or Path(a.out) / "liq_state")
    data = build(Path(a.out), frames, png=not a.no_png, liq_state=liq_state)
    print(f"built {a.out} in {time.time() - t0:.1f}s · {data['asof_kst']} KST · BTC {data['price']:,.0f}")
    print(data["summary"]["line"])
    lq = data.get("liq") or {}
    if lq.get("ok"):
        from .liq.build import top_line
        print(top_line(lq, 3))
        print("liq sources:", " | ".join(f"{x['name']}={'OK' if x['ok'] else 'FAIL'}" for x in lq.get("sources", [])))
    for tf, v in data["timeframes"].items():
        it = v["interpretations"][:1]
        if it:
            a0 = it[0]
            print(f"  {tf}: {a0['name_ko']} · {a0['view']} · 점수 {a0['score']} · 목표 "
                  f"{(a0['target'] or {}).get('price')} · 무효화 {a0['invalidation']['price']}")


if __name__ == "__main__":
    main()
