"""Multi-timeframe data for engine v3.

BTC (design/tuning only):
  1h / 4h : Binance USDT-M perp (data/btcusdt_perp_*.parquet, from 2019-09-08)
  1d      : Bitstamp BTC/USD daily before 2019-09-09, then the perp 1h resampled to UTC days
  1w      : the spliced daily resampled to weeks starting Monday 00:00 UTC
HOLDOUT altcoins (ETH SOL XRP BNB DOGE ADA, never used before v3):
  1h      : Binance spot <SYM> klines before the first perp bar, Binance USDT-M perp after
            (prices of USDT spot and USDT-M perp are near-identical; spot is only warm-up)
  4h/1d/1w: resampled from that 1h series (UTC; weeks start Monday)
  funding : Binance USDT-M funding history (fapi)
Everything is clipped to the frozen research time data/asof.json (2026-12-02 12:00 UTC):
only bars CLOSED by then are kept. Cached to data/v3/*.parquet.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
V3DATA = DATA / "v3"
UA = {"User-Agent": "wave-signal-research/0.3"}
HOLDOUT_COINS = ("ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT", "ADAUSDT")
SPLICE_BTC = pd.Timestamp("2019-09-09", tz="UTC")
OHLCV = ["open", "high", "low", "close", "volume"]


def asof() -> pd.Timestamp:
    return pd.Timestamp(json.loads((DATA / "asof.json").read_text())["asof"])


def _get(url, params, tries=6):
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=30)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (418, 429):
                time.sleep(5 * (i + 1)); continue
            r.raise_for_status()
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))
    raise RuntimeError(url)


def _frame(rows):
    df = pd.DataFrame([r[:6] for r in rows], columns=["t"] + OHLCV)
    df["time"] = pd.to_datetime(df["t"].astype("int64"), unit="ms", utc=True)
    for c in OHLCV:
        df[c] = df[c].astype(float)
    return df.drop(columns="t").drop_duplicates("time").set_index("time").sort_index()


def _klines(base_url, symbol, interval, start_ms, end_ms, limit):
    rows, cur = [], start_ms
    while cur < end_ms:
        js = _get(base_url, {"symbol": symbol, "interval": interval, "startTime": cur, "endTime": end_ms,
                             "limit": limit})
        if not js:
            break
        rows.extend(js)
        if len(js) < limit:
            break
        cur = js[-1][0] + 1
        time.sleep(0.12)
    return _frame(rows) if rows else pd.DataFrame(columns=OHLCV)


def download_coin(sym: str, force=False):
    """1h spliced spot->perp + funding for one holdout coin (cached)."""
    V3DATA.mkdir(parents=True, exist_ok=True)
    p1, pf = V3DATA / f"{sym}_1h.parquet", V3DATA / f"{sym}_funding.parquet"
    if p1.exists() and pf.exists() and not force:
        return
    end_ms = int((asof() + pd.Timedelta("1h")).timestamp() * 1000)
    if not (p1.exists() and force == "funding"):
        _download_klines(sym, p1, end_ms)
    _download_funding(sym, pf, end_ms)


def _download_klines(sym, p1, end_ms):
    perp = _klines("https://fapi.binance.com/fapi/v1/klines", sym, "1h", 0, end_ms, 1500)
    first_perp = perp.index[0]
    spot = _klines("https://api.binance.com/api/v3/klines", sym, "1h", 0, int(first_perp.timestamp() * 1000), 1000)
    spot = spot[spot.index < first_perp]
    df = pd.concat([spot.assign(src="spot"), perp.assign(src="perp")]).sort_index()
    df = df[~df.index.duplicated(keep="last")]
    df.attrs = {}
    df.to_parquet(p1)


def _download_funding(sym, pf, end_ms):
    rows, cur = [], int(pd.Timestamp("2019-09-01", tz="UTC").timestamp() * 1000)
    while cur < end_ms:
        js = _get("https://fapi.binance.com/fapi/v1/fundingRate", {"symbol": sym, "startTime": cur, "limit": 1000})
        if not js:
            break
        rows.extend(js)
        cur = js[-1]["fundingTime"] + 1
        time.sleep(0.2)
    f = pd.DataFrame(rows)
    f["time"] = pd.to_datetime(f["fundingTime"], unit="ms", utc=True).dt.floor("h")
    f["rate"] = f["fundingRate"].astype(float)
    f = f.groupby("time")[["rate"]].sum()
    f.to_parquet(pf)


def resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    kw = dict(label="left", closed="left")
    if rule == "1W":
        rule = "W-MON"
    out = df[OHLCV].resample(rule, **kw).agg({"open": "first", "high": "max", "low": "min", "close": "last",
                                              "volume": "sum"})
    return out.dropna(subset=["open"])


def closed_only(df: pd.DataFrame, step: pd.Timedelta, t: pd.Timestamp) -> pd.DataFrame:
    return df[df.index + step <= t]


def _weekly_from_daily(d1):
    w = resample(d1, "1W")
    return w


def btc_frames(t_asof=None):
    """BTC frames clipped to closed bars at t_asof (default frozen asof)."""
    t = t_asof or asof()
    h1 = pd.read_parquet(DATA / "btcusdt_perp_1h.parquet")[OHLCV]
    h4 = pd.read_parquet(DATA / "btcusdt_perp_4h.parquet")[OHLCV]
    bs = pd.read_parquet(DATA / "bitstamp_btcusd_1d.parquet")[OHLCV]
    h1 = closed_only(h1, pd.Timedelta("1h"), t)
    h4 = closed_only(h4, pd.Timedelta("4h"), t)
    d_perp = resample(h1[h1.index >= SPLICE_BTC], "1D")
    d1 = pd.concat([bs[bs.index < SPLICE_BTC], d_perp])
    d1 = closed_only(d1, pd.Timedelta("1D"), t)
    w1 = closed_only(_weekly_from_daily(d1), pd.Timedelta("7D"), t)
    fund = pd.read_parquet(DATA / "btcusdt_funding.parquet")
    fund = fund[fund.index <= t]
    return dict(h1=h1, h4=h4, d1=d1, w1=w1, fund=fund, perp_start=h1.index[0], sym="BTCUSDT")


def coin_frames(sym: str, t_asof=None):
    t = t_asof or asof()
    raw = pd.read_parquet(V3DATA / f"{sym}_1h.parquet")
    perp_start = raw.index[raw["src"] == "perp"][0]
    h1 = closed_only(raw[OHLCV], pd.Timedelta("1h"), t)
    h4 = closed_only(resample(h1, "4h"), pd.Timedelta("4h"), t)
    d1 = closed_only(resample(h1, "1D"), pd.Timedelta("1D"), t)
    w1 = closed_only(resample(d1, "1W"), pd.Timedelta("7D"), t)
    fund = pd.read_parquet(V3DATA / f"{sym}_funding.parquet")
    fund = fund[fund.index <= t]
    return dict(h1=h1, h4=h4, d1=d1, w1=w1, fund=fund, perp_start=perp_start, sym=sym)


if __name__ == "__main__":
    for s in HOLDOUT_COINS:
        download_coin(s)
        print(s, "downloaded", flush=True)


def btc_long_frames(t_asof=None):
    """BTC 2013-09 .. asof: Bitstamp spot 1h/4h before the first perp bar, perp after
    (used for the primary BTC walk-forward re-validation)."""
    t = t_asof or asof()
    fr = btc_frames(t)
    perp1, perp4 = fr["h1"], fr["h4"]
    b1 = pd.read_parquet(DATA / "bitstamp_btcusd_1h_holdout.parquet")[OHLCV]
    b4 = pd.read_parquet(DATA / "bitstamp_btcusd_4h_holdout.parquet")[OHLCV]
    h1 = pd.concat([b1[b1.index < perp1.index[0]].assign(src="spot"), perp1.assign(src="perp")])
    h4 = pd.concat([b4[b4.index < perp4.index[0]], perp4])
    src = h1.pop("src")
    fr.update(h1=h1, h4=h4, perp_start=perp1.index[0], src=src, sym="BTCUSDT")
    return fr
