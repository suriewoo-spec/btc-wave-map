"""trend_signal(): current state of the frozen, TRAIN-selected trend rule (for later ntfy wiring).

Selected (frozen in trend/selection.json): V11 = vol-target(40%/yr, cap 2x) on V03 = 4h EMA20/50 long-or-flat.
Uses only CLOSED 4h bars of Binance USDT-M BTCUSDT perp.

    from trend.signal import trend_signal
    print(trend_signal())          # dict
    python -m trend.signal         # JSON
"""
import json, os
import numpy as np
import pandas as pd
import requests

from . import strategies as S

HERE = os.path.dirname(os.path.abspath(__file__))


def _klines_4h(limit=600):
    try:
        r = requests.get("https://fapi.binance.com/fapi/v1/klines",
                         params={"symbol": "BTCUSDT", "interval": "4h", "limit": limit}, timeout=20)
        r.raise_for_status()
        k = r.json()
        df = pd.DataFrame(k, columns=["t", "open", "high", "low", "close", "v", "ct", "q", "n", "tb", "tq", "x"])
        df.index = pd.to_datetime(df["t"], unit="ms", utc=True)
        df["ct"] = pd.to_datetime(df["ct"], unit="ms", utc=True)
        src = "binance_fapi"
    except Exception:  # fallback: cached file (may be stale)
        df = pd.read_parquet(os.path.join(HERE, "data", "binance_4h.parquet")).tail(limit)
        df["ct"] = df.index + pd.Timedelta(hours=4) - pd.Timedelta(milliseconds=1)
        src = "cache_trend_data"
    now = pd.Timestamp.now(tz="UTC")
    df = df[df["ct"] < now]  # closed bars only
    return df[["open", "high", "low", "close"]].astype(float), src


def trend_signal():
    sel = json.load(open(os.path.join(HERE, "selection.json")))
    vs = {v["id"]: v for v in S.load_list()}
    base = vs[sel["base_best"]]
    vt = sel["vt_params"]
    df, src = _klines_4h()
    f = S.ema(df["close"], base["fast"])
    s = S.ema(df["close"], base["slow"])
    state = np.where(f > s, 1, 0 if base["mode"] == "long_flat" else -1)
    cur = int(state[-1])
    # bar where current state started (decision bar) -> filled at next bar open
    chg = np.where(state != cur)[0]
    first = (chg[-1] + 1) if len(chg) else 0
    since_close = df.index[first] + pd.Timedelta(hours=4)
    entry_ref = float(df["open"].iloc[first + 1]) if first + 1 < len(df) else float(df["close"].iloc[-1])
    size = float(S.vol_target_size(df, "h4", vt["target_vol"], vt["cap"], vt["days"]).iloc[-1])
    last_close_time = df.index[-1] + pd.Timedelta(hours=4)
    hold = json.load(open(os.path.join(HERE, "results", "HOLDOUT.json")))["gate"]
    direction = {1: "LONG", 0: "FLAT", -1: "SHORT"}[cur]
    return dict(
        strategy=f"{sel['final_selected']} = voltarget({vt['target_vol']:.0%}, cap {vt['cap']}x) on {base['id']}",
        direction=direction,
        entry_ref=round(entry_ref, 1) if cur != 0 else None,
        stop=None,
        exit_rule=("4h 종가 기준 EMA20 < EMA50 이 되면 다음 4h 봉 시가에 청산(고정 손절 없음)" if cur == 1 else
                   "4h 종가 기준 EMA20 > EMA50 이 되면 다음 4h 봉 시가에 롱 진입"),
        size_mult=round(size, 2) if cur != 0 else 0.0,
        size_if_entered_now=round(size, 2),
        size_note="자본 대비 명목 배수(변동성 목표 40%/년, 최대 2배). 하루 1회(00:00 UTC) 20% 넘게 바뀔 때만 조정",
        since=str(since_close),
        ema20=round(float(f.iloc[-1]), 1), ema50=round(float(s.iloc[-1]), 1), last_close=round(float(df["close"].iloc[-1]), 1),
        last_bar_close_utc=str(last_close_time),
        next_check=str(last_close_time + pd.Timedelta(hours=4)),
        data_source=src,
        holdout_gate="PASS" if hold["PASS"] else "FAIL",
        warning=("HOLDOUT 게이트 FAIL(MaxDD %.1f%% > 25%%). 실거래 근거 아님, 관찰용." % (hold["max_dd_1x"]["value"] * 100))
        if not hold["PASS"] else "",
    )


if __name__ == "__main__":
    print(json.dumps(trend_signal(), ensure_ascii=False, indent=1))
