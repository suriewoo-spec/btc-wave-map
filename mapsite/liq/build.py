"""청산맵 glue: refresh the rolling state from every source that answers, run the estimate, attach
Hyperliquid real positions, return the dict that goes into data.json["liq"].

Every source is optional: a failure is recorded (name + reason) and the map is built from whatever
is in docs/liq_state/ plus the sources that worked. Information only.
"""
from __future__ import annotations

import time
from pathlib import Path

import pandas as pd

from . import hyper as HL
from . import model as M
from . import sources as SRC
from . import state as ST

KST = "Asia/Seoul"
LIMITS = ("추정치입니다 · 실제 주문·포지션이 아닙니다 · 방향 예측이 아닙니다. 미결제약정(OI) 증가를 새 포지션으로 보고 "
          "테이커 매수 비율로 롱/숏을 나누고 레버리지 분포를 가정해 계산한 값이라, 실제 레버리지·교차/격리 증거금·추가 증거금·"
          "부분 청산·헤지는 반영하지 못합니다. OI가 줄 때 어떤 포지션이 닫혔는지 모르므로 비례 축소로 단순화했습니다. "
          "Binance 실시간 API·Bybit는 미국 서버에서 막혀 빠지고 Binance는 하루 늦은 공개 파일만 씁니다. "
          "청산 클러스터는 '가격이 가는 곳'이 아니라 '가면 변동성이 커질 수 있는 곳'입니다.")
VENUE_KO = {"okx": "OKX", "gate": "Gate.io", "binance": "Binance(공개 파일)", "hyperliquid": "Hyperliquid"}


def _since_for(oi: pd.DataFrame, venue: str, default: pd.Timestamp) -> pd.Timestamp:
    v = oi[oi["venue"] == venue]
    if v.empty:
        return default
    return max(default, pd.Timestamp(int(v["t"].max()) - 3 * 3600, unit="s", tz="UTC"))


def refresh(state_dir: Path, now: pd.Timestamp, price: float, hl_max: int = HL.MAX_ADDR,
            hl_budget: float = HL.TIME_BUDGET_S) -> list[dict]:
    """Fetch every source into state_dir. -> [{name, ok, detail}]"""
    since = now - pd.Timedelta(days=M.DAYS + 2)
    oi, liq = ST.load_oi(state_dir), ST.load_liq(state_dir)
    log = []

    def rec(name, ok, detail):
        log.append(dict(name=name, ok=bool(ok), detail=str(detail)[:160]))
        print(f"[liq] {name}: {'OK' if ok else 'FAIL'} · {detail}", flush=True)

    t0 = time.time()
    try:
        d = SRC.okx_hourly(_since_for(oi, "okx", since))
        oi = ST.merge_venue(oi, "okx", d)
        rec("OKX OI·테이커 1H", True, f"{len(d)}시간 · 최신 {str(d.index[-1])[:16]} UTC · {time.time() - t0:.0f}s")
    except Exception as e:  # noqa: BLE001 - every source optional
        rec("OKX OI·테이커 1H", False, e)
    try:
        d = SRC.gate_hourly(_since_for(oi, "gate", since))
        oi = ST.merge_venue(oi, "gate", d)
        liq = ST.merge_liq(liq, d)
        rec("Gate.io contract_stats 1h (OI·실제 청산)", True, f"{len(d)}시간 · 최신 {str(d.index[-1])[:16]} UTC")
    except Exception as e:  # noqa: BLE001
        rec("Gate.io contract_stats 1h (OI·실제 청산)", False, e)
    # data.binance.vision: one file per day, only days we do not have yet (published with ~1 day lag)
    have = oi[oi["venue"] == "binance"]
    days_have = set(pd.to_datetime(have["t"].astype("int64"), unit="s", utc=True).dt.strftime("%Y-%m-%d")
                    .value_counts().loc[lambda s: s >= 20].index) if len(have) else set()
    want = [d.strftime("%Y-%m-%d") for d in pd.date_range(since.normalize(), now.normalize() - pd.Timedelta(days=1))]
    todo = [d for d in want if d not in days_have]
    got, miss, err = 0, [], None
    for day in todo:
        try:
            oi = ST.merge_venue(oi, "binance", SRC.binance_day(day))
            got += 1
        except Exception as e:  # noqa: BLE001
            miss.append(day)
            err = e
    n_have = len(days_have) + got
    ok = n_have > 0 and (got > 0 or not todo or miss == [want[-1]])
    rec("data.binance.vision metrics (하루 늦음)", ok,
        f"새 {got}일 · 보유 {n_have}일" + (f" · 미수신 {len(miss)}일 ({miss[-1]}: {err})" if miss else ""))
    try:
        h = SRC.hl_btc_oi()
        row = pd.DataFrame({"oi_usd": [h["oi_usd"]], "buy_ratio": [float("nan")]}, index=[now.floor("h")])
        oi = ST.merge_venue(oi, "hyperliquid", row)
        rec("Hyperliquid OI 스냅숏", True, f"{h['oi_btc']:,.0f} BTC · {M.usd_ko(h['oi_usd'])}")
    except Exception as e:  # noqa: BLE001
        rec("Hyperliquid OI 스냅숏", False, e)
    ST.save(state_dir, oi, liq, now)
    # Hyperliquid real positions (top N addresses)
    try:
        addrs, how = HL.addresses(state_dir, now.timestamp(), hl_max)
        t1 = time.time()
        pos, n_q = HL.btc_positions(addrs, hl_budget)
        agg = HL.aggregate(pos, price)
        agg.update(asof_utc=str(now.floor("s")), n_addr=n_q, n_addr_list=len(addrs))
        if n_q == 0:
            raise SRC.SourceError("clearinghouseState: 0 addresses answered")
        ST.save_json(state_dir, ST.HLPOS_FILE, agg)
        rec("Hyperliquid 실제 포지션", True,
            f"주소 {n_q}/{len(addrs)}개 조회({how}) · BTC 포지션 {agg['n_pos']}개 · {time.time() - t1:.0f}s")
    except Exception as e:  # noqa: BLE001
        rec("Hyperliquid 실제 포지션", False, e)
    return log


def recent_okx_liqs() -> dict | None:
    try:
        rows = SRC.okx_recent_liqs()
    except Exception:  # noqa: BLE001
        return None
    if not rows:
        return None
    t0, t1 = min(r["t"] for r in rows), max(r["t"] for r in rows)
    lu = sum(r["usd"] for r in rows if r["side"] == "long")
    su = sum(r["usd"] for r in rows if r["side"] == "short")
    return dict(n=len(rows), long_usd=round(lu), short_usd=round(su), long_ko=M.usd_ko(lu), short_ko=M.usd_ko(su),
                minutes=round((t1 - t0) / 60), until_utc=str(pd.Timestamp(t1, unit="s", tz="UTC"))[:16])


def build_liq(h1: pd.DataFrame, price: float, state_dir: Path, zones: dict | None = None,
              network: bool = True, now: pd.Timestamp | None = None, **kw) -> dict:
    now = now or pd.Timestamp.now(tz="UTC")
    state_dir = Path(state_dir)
    log = refresh(state_dir, now, price, **kw) if network else []
    oi = ST.load_oi(state_dir)
    venues = {v: ST.venue_frame(oi, v) for v in sorted(oi["venue"].unique())} if len(oi) else {}
    if not venues:
        return dict(ok=False, sources=log, limits=LIMITS, error="OI 데이터가 하나도 없습니다.")
    liq = ST.load_liq(state_dir)
    bars = h1[h1.index >= now - pd.Timedelta(days=M.DAYS)][["open", "high", "low", "close"]]
    res = M.run(bars, venues, liq)
    p = price
    top_above = M.clusters(res["grid"], res["short"], p, "short")
    top_below = M.clusters(res["grid"], res["long"], p, "long")
    M.mark_zones(zones, top_above + top_below)
    hl = ST.load_json(state_dir, ST.HLPOS_FILE)
    used = [dict(venue=v, name=VENUE_KO.get(v, v), bars=res["used_bars"][v], last_utc=(res["last_t"][v] or "")[:16])
            for v in res["used_bars"] if res["used_bars"][v] > 0]
    asof = now.floor("min")
    return dict(
        ok=True, asof_utc=str(asof)[:16], asof_kst=asof.tz_convert(KST).strftime("%Y-%m-%d %H:%M"), price=round(p, 1),
        bins=M.bins_payload(res), bin_pct=M.BIN * 100, top_above=top_above, top_below=top_below,
        imbalance=M.imbalance(res, p), validation=res.get("validation"), venues=used, sources=log,
        okx_recent=recent_okx_liqs() if network else None, hl=hl,
        params=dict(days=M.DAYS, lev={str(k): v for k, v in M.LEV.items()}, mmr=M.MMR, half_life_d=M.HALF_LIFE_D,
                    bin_pct=M.BIN * 100, clamp=list(M.CLAMP)),
        method=(f"최근 {M.DAYS}일 1시간 봉마다 거래소별 OI 증가분을 그 봉 대표가((고+저+종)/3)에 새로 들어온 포지션으로 보고, "
                f"테이커 매수 비율(0.3~0.7로 제한)로 롱/숏을 나눈 뒤 레버리지 5·10·20·25·50·100배(비중 10·25·20·15·20·10%), "
                f"유지증거금 {M.MMR * 100:g}%로 청산가를 계산해 {M.BIN * 100:g}% 가격 칸에 쌓음. OI가 줄면 비례 축소, "
                f"반감기 {M.HALF_LIFE_D:g}일로 감쇠, 가격이 닿은 칸은 청산된 것으로 보고 지움."),
        limits=LIMITS,
    )


def top_line(liq: dict | None, n: int = 2) -> str | None:
    """One ntfy line with the top clusters (used inside existing change messages)."""
    if not liq or not liq.get("ok"):
        return None
    def f(c):
        return f"{c['low']:,.0f}~{c['high']:,.0f} {c['usd_ko']}"
    up = " · ".join(f(c) for c in liq.get("top_above", [])[:n]) or "-"
    dn = " · ".join(f(c) for c in liq.get("top_below", [])[:n]) or "-"
    return f"청산맵(추정): 위 숏청산 {up} / 아래 롱청산 {dn}"
