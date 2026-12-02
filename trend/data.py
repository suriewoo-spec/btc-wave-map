"""Data for trend study. Writes only to trend/data/.

- Binance perp (TRAIN + contaminated): copied from wave-signal/data cache (read-only), resampled to 1d.
- Bitstamp BTC/USD spot (HOLDOUT): downloaded via public OHLC API (paginated, polite).
"""
import os, time, json
import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
DDIR = os.path.join(HERE, "data")
SRC = os.path.join(os.path.dirname(HERE), "data")  # wave-signal/data (read only)
os.makedirs(DDIR, exist_ok=True)

OHLC = ["open", "high", "low", "close"]


def _resample(df, rule):
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    return df[OHLC].resample(rule, label="left", closed="left").agg(agg).dropna()


def build_binance():
    h4 = pd.read_parquet(os.path.join(SRC, "btcusdt_perp_4h.parquet"))[OHLC].astype(float)
    fund = pd.read_parquet(os.path.join(SRC, "btcusdt_funding.parquet"))[["rate"]].astype(float)
    d1 = _resample(h4, "1D")
    h4.to_parquet(os.path.join(DDIR, "binance_4h.parquet"))
    d1.to_parquet(os.path.join(DDIR, "binance_1d.parquet"))
    fund.to_parquet(os.path.join(DDIR, "binance_funding.parquet"))
    return h4, d1, fund


def _bitstamp(step, start, end):
    url = "https://www.bitstamp.net/api/v2/ohlc/btcusd/"
    rows, s = [], start
    while s < end:
        r = requests.get(url, params={"step": step, "limit": 1000, "start": s}, timeout=30,
                         headers={"User-Agent": "research-client"})
        r.raise_for_status()
        o = r.json()["data"]["ohlc"]
        if not o:
            break
        rows += o
        last = int(o[-1]["timestamp"])
        if last + step <= s:
            break
        s = last + step
        time.sleep(0.6)
    df = pd.DataFrame(rows)
    df["time"] = pd.to_datetime(df["timestamp"].astype(int), unit="s", utc=True)
    df = df.drop_duplicates("time").set_index("time").sort_index()
    df = df[OHLC + ["volume"]].astype(float)
    return df[(df.index >= pd.Timestamp(start, unit="s", tz="UTC")) & (df.index < pd.Timestamp(end, unit="s", tz="UTC"))]


def build_bitstamp():
    start = int(pd.Timestamp("2013-06-01", tz="UTC").timestamp())
    end = int(pd.Timestamp("2019-09-01", tz="UTC").timestamp())
    out = {}
    for step, name in [(14400, "4h"), (86400, "1d")]:
        p = os.path.join(DDIR, f"bitstamp_{name}.parquet")
        if os.path.exists(p):
            out[name] = pd.read_parquet(p)
            continue
        df = _bitstamp(step, start, end)
        # Bitstamp emits bars with zero volume; keep them (price continuous). Fill any missing bar by ffill close.
        freq = "4h" if name == "4h" else "1D"
        idx = pd.date_range(df.index[0], df.index[-1], freq=freq)
        miss = len(idx) - len(df)
        df = df.reindex(idx)
        c = df["close"].ffill()
        for k in ["open", "high", "low"]:
            df[k] = df[k].fillna(c)
        df["close"] = c
        df["volume"] = df["volume"].fillna(0)
        df.index.name = "time"
        df.to_parquet(p)
        json.dump({"bars": len(df), "filled_missing": int(miss), "downloaded_utc": pd.Timestamp.utcnow().isoformat()},
                  open(os.path.join(DDIR, f"bitstamp_{name}_meta.json"), "w"))
        out[name] = df
    return out


def load(period):
    """Return dict(h4, d1, funding) incl. warm-up history; trading window applied by the backtester."""
    if period in ("TRAIN", "CONTAM"):
        h4 = pd.read_parquet(os.path.join(DDIR, "binance_4h.parquet"))
        d1 = pd.read_parquet(os.path.join(DDIR, "binance_1d.parquet"))
        f = pd.read_parquet(os.path.join(DDIR, "binance_funding.parquet"))["rate"]
        if period == "TRAIN":
            h4, d1, f = h4[:"2022-12-31"], d1[:"2022-12-31"], f[:"2022-12-31"]
        return dict(h4=h4, d1=d1, funding=f)
    if period == "HOLDOUT":
        h4 = pd.read_parquet(os.path.join(DDIR, "bitstamp_4h.parquet"))[OHLC]
        d1 = pd.read_parquet(os.path.join(DDIR, "bitstamp_1d.parquet"))[OHLC]
        return dict(h4=h4, d1=d1, funding=None)
    raise ValueError(period)


WINDOWS = {
    "TRAIN": ("2020-04-01", "2022-12-31"),
    "HOLDOUT": ("2014-01-01", "2019-08-31"),
    "CONTAM": ("2023-01-01", None),
}

if __name__ == "__main__":
    h4, d1, f = build_binance()
    print("binance", h4.shape, d1.shape, f.shape)
    b = build_bitstamp()
    # sanity only: shapes and date range (no returns / no strategy results looked at)
    for k, v in b.items():
        print("bitstamp", k, v.shape, v.index[0], v.index[-1])
