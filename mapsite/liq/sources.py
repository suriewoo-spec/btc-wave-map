"""Public liquidation-map inputs that work without API keys and (as far as known) from US-hosted
GitHub runners. Binance fapi / Bybit are NOT used (blocked there).

Every fetcher returns a DataFrame indexed by hourly UTC timestamps (bar open) with
  oi_usd     open interest in USD at that hour
  buy_ratio  taker buy volume / (buy + sell), 0..1 (NaN if unknown)
and raises on failure; the caller records which sources worked.
"""
from __future__ import annotations

import io
import time
import zipfile

import numpy as np
import pandas as pd
import requests

UA = {"User-Agent": "wave-map-liq/0.1"}
TIMEOUT = 25
OKX = "https://www.okx.com"
GATE = "https://api.gateio.ws/api/v4/futures/usdt/contract_stats"
BVISION = "https://data.binance.vision/data/futures/um/daily/metrics/BTCUSDT/BTCUSDT-metrics-{d}.zip"
HL_INFO = "https://api.hyperliquid.xyz/info"
OKX_CT_VAL = 0.01  # BTC per BTC-USDT-SWAP contract


class SourceError(Exception):
    pass


def _get(url, params=None, tries=3, sleep=1.5):
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=TIMEOUT)
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}"
            if r.status_code in (403, 404, 451):
                break
        except requests.RequestException as e:
            last = type(e).__name__
        time.sleep(sleep * (i + 1))
    raise SourceError(f"{url.split('?')[0]} -> {last}")


def _hour(ts_s) -> pd.DatetimeIndex:
    return pd.to_datetime(np.asarray(ts_s, dtype="int64"), unit="s", utc=True).floor("h")


# ------------------------------------------------------------------ OKX
def _okx_paged(path, params, since: pd.Timestamp, max_pages=25):
    rows, end = [], None
    for _ in range(max_pages):
        p = dict(params)
        if end is not None:
            p["end"] = str(end)
        js = _get(OKX + path, p).json()
        if js.get("code") != "0":
            raise SourceError(f"OKX {path}: {js.get('msg')}")
        d = js.get("data") or []
        if not d:
            break
        rows.extend(d)
        oldest = min(int(r[0]) for r in d)
        if oldest <= since.timestamp() * 1000:
            break
        end = oldest
        time.sleep(0.45)  # rubik endpoints: 5 req / 2 s
    return rows


def okx_hourly(since: pd.Timestamp) -> pd.DataFrame:
    """OKX BTC-USDT-SWAP hourly OI (USD) + taker buy ratio. History ~ 50-60 days."""
    oi = _okx_paged("/api/v5/rubik/stat/contracts/open-interest-history",
                    {"instId": "BTC-USDT-SWAP", "period": "1H", "limit": "100"}, since)
    if not oi:
        raise SourceError("OKX OI: empty")
    a = pd.DataFrame(oi).iloc[:, [0, 3]]
    a.columns = ["t", "oi_usd"]
    a.index = _hour(a["t"].astype("int64") // 1000)
    df = a[["oi_usd"]].astype(float)
    try:
        tk = _okx_paged("/api/v5/rubik/stat/taker-volume-contract",
                        {"instId": "BTC-USDT-SWAP", "period": "1H", "limit": "100"}, since)
        b = pd.DataFrame(tk).iloc[:, :3]
        b.columns = ["t", "sell", "buy"]  # OKX order: ts, sellVol, buyVol
        b.index = _hour(b["t"].astype("int64") // 1000)
        b = b[["sell", "buy"]].astype(float)
        df = df.join((b["buy"] / (b["buy"] + b["sell"]).replace(0, np.nan)).rename("buy_ratio"), how="left")
    except SourceError:
        df["buy_ratio"] = np.nan
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df[df.index >= since]


def okx_recent_liqs(limit=100) -> list[dict]:
    """Recent filled liquidation orders (≈ the last hour). posSide long = a long was liquidated."""
    js = _get(OKX + "/api/v5/public/liquidation-orders",
              {"instType": "SWAP", "uly": "BTC-USDT", "state": "filled", "limit": str(limit)}).json()
    if js.get("code") != "0":
        raise SourceError(f"OKX liq: {js.get('msg')}")
    out = []
    for blk in js.get("data") or []:
        if blk.get("instId") != "BTC-USDT-SWAP":
            continue
        for d in blk.get("details") or []:
            px = float(d["bkPx"])
            out.append(dict(t=int(d["ts"]) // 1000, side=d.get("posSide"), price=px,
                            usd=float(d["sz"]) * OKX_CT_VAL * px))
    return out


# ------------------------------------------------------------------ Gate.io
def gate_hourly(since: pd.Timestamp) -> pd.DataFrame:
    """Gate.io BTC_USDT hourly: OI (USD), taker buy ratio, and ACTUAL long/short liquidations (USD)."""
    rows, frm = [], int(since.timestamp())
    now = int(time.time())
    for _ in range(10):
        d = _get(GATE, {"contract": "BTC_USDT", "interval": "1h", "limit": "1000", "from": str(frm)}).json()
        if not isinstance(d, list) or not d:
            break
        rows.extend(d)
        last = max(int(r["time"]) for r in d)
        if len(d) < 1000 or last >= now - 3600:
            break
        frm = last + 3600
        time.sleep(0.3)
    if not rows:
        raise SourceError("Gate contract_stats: empty")
    df = pd.DataFrame(rows)
    df.index = _hour(df["time"])
    lt, st = df["long_taker_size"].astype(float), df["short_taker_size"].astype(float)
    out = pd.DataFrame(index=df.index)
    out["oi_usd"] = df["open_interest_usd"].astype(float)
    out["buy_ratio"] = lt / (lt + st).replace(0, np.nan)
    out["long_liq_usd"] = df["long_liq_usd"].astype(float)
    out["short_liq_usd"] = df["short_liq_usd"].astype(float)
    out = out[~out.index.duplicated(keep="last")].sort_index()
    return out[out.index >= since]


# ------------------------------------------------------------------ data.binance.vision
def binance_day(day: str) -> pd.DataFrame:
    """One daily metrics file (5m OI value + taker buy/sell ratio) -> hourly rows. 404 = not yet published."""
    r = _get(BVISION.format(d=day), tries=2, sleep=1.0)
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        raw = pd.read_csv(z.open(z.namelist()[0]))
    t = pd.to_datetime(raw["create_time"], utc=True)
    ratio = raw["sum_taker_long_short_vol_ratio"].astype(float)
    df = pd.DataFrame({"oi_usd": raw["sum_open_interest_value"].astype(float).values,
                       "buy_ratio": (ratio / (1 + ratio)).values}, index=t)
    h = df.resample("1h").agg({"oi_usd": "last", "buy_ratio": "mean"}).dropna(subset=["oi_usd"])
    return h


# ------------------------------------------------------------------ Hyperliquid
def hl_post(body: dict, tries=4):
    last = None
    for i in range(tries):
        try:
            r = requests.post(HL_INFO, json=body, headers=UA, timeout=TIMEOUT)
            if r.status_code == 200:
                return r.json()
            last = f"HTTP {r.status_code}"
            if r.status_code == 429:
                time.sleep(5 * (i + 1))
                continue
        except requests.RequestException as e:
            last = type(e).__name__
        time.sleep(1.5 * (i + 1))
    raise SourceError(f"Hyperliquid {body.get('type')} -> {last}")


def hl_btc_oi() -> dict:
    meta, ctx = hl_post({"type": "metaAndAssetCtxs"})
    i = [u["name"] for u in meta["universe"]].index("BTC")
    c = ctx[i]
    oi_btc, mark = float(c["openInterest"]), float(c["markPx"])
    return dict(oi_btc=oi_btc, mark=mark, oi_usd=oi_btc * mark)
