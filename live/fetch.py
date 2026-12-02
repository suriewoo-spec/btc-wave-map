"""Recent market data for the paper runner (no local cache needed; safe on a fresh CI box).

Primary: Binance USDT-M BTCUSDT 1h/4h (same source as TRAIN). Binance blocks some regions
(HTTP 451/403, e.g. US-hosted GitHub runners); then we fall back to Bitstamp BTC/USD spot
1h/4h (the HOLDOUT source) and say so in the state and the messages.
Daily higher-degree context: Bitstamp BTC/USD daily since 2011 (as in the backtest).
"""
from __future__ import annotations

import time

import pandas as pd
import requests

UA = {"User-Agent": "wave-signal-paper/0.2"}
FAPI = "https://fapi.binance.com/fapi/v1/klines"
BSTAMP = "https://www.bitstamp.net/api/v2/ohlc/btcusd/"
START_4H = pd.Timestamp("2019-09-08", tz="UTC")  # same first bar as the backtest data
H1_BARS = 1000


class Blocked(Exception):
    pass


def _get(url, params, tries=4):
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=30)
        except requests.RequestException as e:  # network hiccup
            last = e
            time.sleep(2 * (i + 1))
            continue
        if r.status_code in (451, 403):
            raise Blocked(f"{url} -> HTTP {r.status_code}")
        if r.status_code == 200:
            return r.json()
        last = RuntimeError(f"HTTP {r.status_code}")
        time.sleep(3 * (i + 1))
    raise RuntimeError(f"failed {url}: {last}")


def _binance(interval, start_ms=None, limit_total=None):
    rows, cur = [], start_ms
    if cur is None:  # last `limit_total` bars
        js = _get(FAPI, {"symbol": "BTCUSDT", "interval": interval, "limit": min(1500, limit_total)})
        rows = js
    else:
        now_ms = int(time.time() * 1000)
        while cur < now_ms:
            js = _get(FAPI, {"symbol": "BTCUSDT", "interval": interval, "startTime": cur, "limit": 1500})
            if not js:
                break
            rows.extend(js)
            if len(js) < 1500:
                break
            cur = js[-1][0] + 1
            time.sleep(0.25)
    df = pd.DataFrame(rows).iloc[:, :7]
    df.columns = ["open_time", "open", "high", "low", "close", "volume", "close_time"]
    df["time"] = pd.to_datetime(df["open_time"].astype("int64"), unit="ms", utc=True)
    df["close_time"] = pd.to_datetime(df["close_time"].astype("int64") + 1, unit="ms", utc=True)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    return df.drop(columns="open_time").drop_duplicates("time").set_index("time").sort_index()


def _bitstamp(step, start=None, n_last=None, pause=0.5):
    now = int(time.time())
    if start is None:
        start = pd.Timestamp(now - step * n_last, unit="s", tz="UTC")
    rows, cur = [], int(start.timestamp())
    while cur < now:
        end = min(now + step, cur + step * 999)
        js = _get(BSTAMP, {"step": step, "limit": 1000, "start": cur, "end": end})
        rows.extend(js.get("data", {}).get("ohlc", []))
        cur = end + step
        time.sleep(pause)
    df = pd.DataFrame(rows)
    df["time"] = pd.to_datetime(df["timestamp"].astype("int64"), unit="s", utc=True)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df = df.drop_duplicates("time").set_index("time").sort_index()[["open", "high", "low", "close", "volume"]]
    df = df[(df["high"] > 0) & (df["low"] > 0)]
    df["close_time"] = df.index + pd.Timedelta(seconds=step)
    return df


def fetch_all(source="auto"):
    """Returns dict(h1, h4, d1, source). Frames include the still-forming last bar (if the
    exchange returns it); callers split closed/forming by close_time."""
    src = source
    if source in ("auto", "binance"):
        try:
            h4 = _binance("4h", start_ms=int(START_4H.timestamp() * 1000))
            h1 = _binance("1h", limit_total=H1_BARS)
            src = "binance-usdm"
        except Blocked:
            if source == "binance":
                raise
            src = "bitstamp-spot(binance blocked)"
    if not src.startswith("binance"):
        h4 = _bitstamp(14400, start=START_4H)
        h1 = _bitstamp(3600, n_last=H1_BARS)
    d1 = _bitstamp(86400, start=pd.Timestamp("2011-08-01", tz="UTC"))
    return dict(h1=h1, h4=h4, d1=d1, source=src)
