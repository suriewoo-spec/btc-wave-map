"""Bitstamp BTC/USD spot OHLC (hourly / 4h) for the untouched HOLDOUT 2014-01 .. 2019-08.

Polite pagination: limit=1000, start/end windows, 1.2 s between requests. Cached to
data/bitstamp_btcusd_{1h,4h}_holdout.parquet. Missing bars (exchange outages, e.g. the
2015-01-05..09 halt) are filled as flat bars at the previous close with volume 0 and
flagged in column `filled` so they can be reported.
"""
from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
URL = "https://www.bitstamp.net/api/v2/ohlc/btcusd/"
UA = {"User-Agent": "wave-signal-research/0.2"}
# warm-up starts before the holdout so indicators/zigzags are formed; trades are only
# counted from HOLDOUT_START.
FETCH_START = pd.Timestamp("2013-09-01", tz="UTC")
HOLDOUT_START = pd.Timestamp("2014-01-01", tz="UTC")
HOLDOUT_END = pd.Timestamp("2019-09-01", tz="UTC")  # exclusive


def _get(params, tries=6):
    for i in range(tries):
        try:
            r = requests.get(URL, params=params, headers=UA, timeout=30)
            if r.status_code == 200:
                return r.json()
            time.sleep(5 * (i + 1))
        except requests.RequestException:
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"bitstamp failed {params}")


def fetch_ohlc(step: int, start: pd.Timestamp, end: pd.Timestamp, pause=1.2) -> pd.DataFrame:
    rows = []
    cur = int(start.timestamp())
    stop = int(end.timestamp())
    while cur < stop:
        win_end = min(stop, cur + step * 999)
        js = _get({"step": step, "limit": 1000, "start": cur, "end": win_end})
        data = js.get("data", {}).get("ohlc", [])
        if data:
            rows.extend(data)
        cur = win_end + step
        time.sleep(pause)
    df = pd.DataFrame(rows)
    df["time"] = pd.to_datetime(df["timestamp"].astype("int64"), unit="s", utc=True)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df = df.drop_duplicates("time").set_index("time").sort_index()[["open", "high", "low", "close", "volume"]]
    df = df[(df.index >= start) & (df.index < end)]
    return df


def regularize(df: pd.DataFrame, freq: str) -> pd.DataFrame:
    full = pd.date_range(df.index[0], df.index[-1], freq=freq, tz="UTC")
    out = df.reindex(full)
    filled = out["close"].isna()
    out["close"] = out["close"].ffill()
    for c in ["open", "high", "low"]:
        out[c] = out[c].fillna(out["close"])
    out["volume"] = out["volume"].fillna(0.0)
    # zero-range junk bars with nonpositive prices are dropped upstream; guard anyway
    out["filled"] = filled
    out.index.name = "time"
    return out


def resample_4h(h1: pd.DataFrame) -> pd.DataFrame:
    agg = h1.resample("4h", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return agg.dropna()


def load_holdout(update=False):
    DATA_DIR.mkdir(exist_ok=True)
    p1 = DATA_DIR / "bitstamp_btcusd_1h_holdout.parquet"
    p4 = DATA_DIR / "bitstamp_btcusd_4h_holdout.parquet"
    if p1.exists() and p4.exists() and not update:
        return pd.read_parquet(p1), pd.read_parquet(p4)
    raw1 = fetch_ohlc(3600, FETCH_START, HOLDOUT_END)
    h1 = regularize(raw1, "1h")
    h1.to_parquet(p1)
    raw4 = fetch_ohlc(14400, FETCH_START, HOLDOUT_END)
    h4 = regularize(raw4, "4h")
    h4.to_parquet(p4)
    return h1, h4


if __name__ == "__main__":
    h1, h4 = load_holdout(update=True)
    for name, df in (("1h", h1), ("4h", h4)):
        print(name, len(df), df.index[0], df.index[-1], "filled bars:", int(df["filled"].sum()))
