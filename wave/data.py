"""Data download + cache.

- Binance USDT-M perpetual BTCUSDT klines (1h, 4h) from 2019-09 via fapi (1500/req)
- Binance funding-rate history
- Bitstamp BTC/USD daily spot since 2011 (higher-degree context; Neely prefers cash data)

Everything is cached to data/*.parquet. `update=True` only appends newer rows.
Fallback for klines: data.binance.vision monthly zips (noted in the frame attrs).
"""
from __future__ import annotations

import io
import time
import zipfile
from pathlib import Path

import pandas as pd
import requests

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FAPI = "https://fapi.binance.com"
START = pd.Timestamp("2019-09-01", tz="UTC")
UA = {"User-Agent": "wave-signal-research/0.1"}


def _get(url, params, tries=5):
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=30)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (418, 429):
                time.sleep(5 * (i + 1))
                continue
            r.raise_for_status()
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"failed {url}")


def _klines_api(interval: str, start_ms: int) -> pd.DataFrame:
    rows = []
    cur = start_ms
    now_ms = int(time.time() * 1000)
    while cur < now_ms:
        js = _get(f"{FAPI}/fapi/v1/klines", {"symbol": "BTCUSDT", "interval": interval,
                                             "startTime": cur, "limit": 1500})
        if not js:
            break
        rows.extend(js)
        last_open = js[-1][0]
        if len(js) < 1500:
            break
        cur = last_open + 1
        time.sleep(0.15)
    return _kl_frame(rows)


def _kl_frame(rows) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "close_time"])
    df = pd.DataFrame(rows).iloc[:, :7]
    df.columns = ["open_time", "open", "high", "low", "close", "volume", "close_time"]
    df["time"] = pd.to_datetime(df["open_time"].astype("int64"), unit="ms", utc=True)
    df["close_time"] = pd.to_datetime(df["close_time"].astype("int64"), unit="ms", utc=True)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    return df.drop(columns="open_time").drop_duplicates("time").set_index("time").sort_index()


def _klines_vision(interval: str) -> pd.DataFrame:
    """Fallback: monthly zip dumps from data.binance.vision."""
    rows = []
    for m in pd.date_range(START, pd.Timestamp.utcnow(), freq="MS"):
        url = (f"https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/{interval}/"
               f"BTCUSDT-{interval}-{m:%Y-%m}.zip")
        r = requests.get(url, headers=UA, timeout=60)
        if r.status_code != 200:
            continue
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            raw = z.read(z.namelist()[0]).decode()
        lines = [l.split(",") for l in raw.strip().splitlines() if l and l[0].isdigit()]
        rows.extend(lines)
    return _kl_frame(rows)


def load_klines(interval: str, update: bool = False) -> pd.DataFrame:
    path = DATA_DIR / f"btcusdt_perp_{interval}.parquet"
    if path.exists():
        df = pd.read_parquet(path)
        if not update:
            return df
        start_ms = int(df.index[-1].timestamp() * 1000)
        new = _klines_api(interval, start_ms)
        df = pd.concat([df[df.index < new.index[0]] if len(new) else df, new])
    else:
        try:
            df = _klines_api(interval, int(START.timestamp() * 1000))
        except Exception as e:  # pragma: no cover - network fallback
            print(f"fapi blocked ({e}); falling back to data.binance.vision")
            df = _klines_vision(interval)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    DATA_DIR.mkdir(exist_ok=True)
    df.to_parquet(path)
    return df


def load_funding(update: bool = False) -> pd.DataFrame:
    path = DATA_DIR / "btcusdt_funding.parquet"
    if path.exists() and not update:
        return pd.read_parquet(path)
    rows = []
    cur = int(START.timestamp() * 1000)
    if path.exists():
        old = pd.read_parquet(path)
        cur = int(old.index[-1].timestamp() * 1000) + 1
    now_ms = int(time.time() * 1000)
    while cur < now_ms:
        js = _get(f"{FAPI}/fapi/v1/fundingRate", {"symbol": "BTCUSDT", "startTime": cur, "limit": 1000})
        if not js:
            break
        rows.extend(js)
        cur = js[-1]["fundingTime"] + 1
        if len(js) < 1000:
            break
        time.sleep(0.2)
    df = pd.DataFrame(rows)
    if len(df):
        df["time"] = pd.to_datetime(df["fundingTime"], unit="ms", utc=True)
        df["rate"] = df["fundingRate"].astype(float)
        df = df.set_index("time")[["rate"]]
    if path.exists():
        df = pd.concat([pd.read_parquet(path), df]) if len(df) else pd.read_parquet(path)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df.to_parquet(path)
    return df


def load_bitstamp_daily(update: bool = False) -> pd.DataFrame:
    path = DATA_DIR / "bitstamp_btcusd_1d.parquet"
    if path.exists() and not update:
        return pd.read_parquet(path)
    start = int(pd.Timestamp("2011-08-01", tz="UTC").timestamp())
    rows = []
    now = int(time.time())
    while start < now:
        js = _get("https://www.bitstamp.net/api/v2/ohlc/btcusd/",
                  {"step": 86400, "limit": 1000, "start": start})
        data = js.get("data", {}).get("ohlc", [])
        if not data:
            break
        rows.extend(data)
        last = int(data[-1]["timestamp"])
        if last <= start:
            break
        start = last + 86400
        time.sleep(0.3)
    df = pd.DataFrame(rows)
    df["time"] = pd.to_datetime(df["timestamp"].astype("int64"), unit="s", utc=True)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df = df.drop_duplicates("time").set_index("time").sort_index()[["open", "high", "low", "close", "volume"]]
    df = df[(df["high"] > 0) & (df["low"] > 0)]
    df.to_parquet(path)
    return df


def load_all(update: bool = False):
    return {
        "1h": load_klines("1h", update),
        "4h": load_klines("4h", update),
        "funding": load_funding(update),
        "1d": load_bitstamp_daily(update),
    }


if __name__ == "__main__":
    d = load_all(update=True)
    for k, v in d.items():
        print(k, len(v), v.index[0], v.index[-1])
