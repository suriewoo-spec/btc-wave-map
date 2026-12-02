"""Rolling state in docs/liq_state/ (committed by the workflow, kept well under 5 MB):

  oi_hourly.csv     t,venue,oi_usd,buy_ratio   hourly OI per venue (okx, gate, binance, hyperliquid)
  gate_liq.csv      t,long_liq_usd,short_liq_usd   Gate.io ACTUAL hourly liquidations (validation)
  hl_addresses.json leaderboard address cache (refreshed daily)
  hl_positions.json last Hyperliquid real-position aggregate (shown if the next fetch fails)

Rows older than KEEP_DAYS are dropped on every save.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

KEEP_DAYS = 100
OI_FILE, LIQ_FILE, HLPOS_FILE = "oi_hourly.csv", "gate_liq.csv", "hl_positions.json"


def _ts(idx) -> np.ndarray:
    i = pd.DatetimeIndex(idx)
    if i.tz is None:
        i = i.tz_localize("UTC")
    return np.asarray((i - pd.Timestamp(0, tz="UTC")) // pd.Timedelta("1s"), dtype="int64")


def load_oi(d: Path) -> pd.DataFrame:
    p = Path(d) / OI_FILE
    if not p.exists():
        return pd.DataFrame(columns=["t", "venue", "oi_usd", "buy_ratio"])
    return pd.read_csv(p)


def venue_frame(oi: pd.DataFrame, venue: str) -> pd.DataFrame:
    v = oi[oi["venue"] == venue]
    df = pd.DataFrame({"oi_usd": v["oi_usd"].astype(float).values, "buy_ratio": v["buy_ratio"].astype(float).values},
                      index=pd.to_datetime(v["t"].astype("int64").values, unit="s", utc=True))
    return df[~df.index.duplicated(keep="last")].sort_index()


def merge_venue(oi: pd.DataFrame, venue: str, new: pd.DataFrame) -> pd.DataFrame:
    """Upsert hourly rows of one venue (new values win)."""
    if new is None or new.empty:
        return oi
    add = pd.DataFrame({"t": _ts(new.index), "venue": venue, "oi_usd": new["oi_usd"].round(0).values,
                        "buy_ratio": new["buy_ratio"].round(4).values if "buy_ratio" in new else np.nan})
    both = pd.concat([oi, add], ignore_index=True)
    both["t"] = both["t"].astype("int64")
    return both.drop_duplicates(["t", "venue"], keep="last").sort_values(["venue", "t"]).reset_index(drop=True)


def load_liq(d: Path) -> pd.DataFrame:
    p = Path(d) / LIQ_FILE
    if not p.exists():
        return pd.DataFrame(columns=["long_liq_usd", "short_liq_usd"])
    raw = pd.read_csv(p)
    df = raw[["long_liq_usd", "short_liq_usd"]].astype(float)
    df.index = pd.to_datetime(raw["t"].astype("int64").values, unit="s", utc=True)
    return df


def merge_liq(old: pd.DataFrame, new: pd.DataFrame | None) -> pd.DataFrame:
    if new is None or new.empty:
        return old
    both = pd.concat([old, new[["long_liq_usd", "short_liq_usd"]]])
    return both[~both.index.duplicated(keep="last")].sort_index()


def save(d: Path, oi: pd.DataFrame, liq: pd.DataFrame, now: pd.Timestamp):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    cut = int((now - pd.Timedelta(days=KEEP_DAYS)).timestamp())
    oi = oi[oi["t"].astype("int64") >= cut]
    oi.to_csv(d / OI_FILE, index=False, float_format="%.4f")
    liq = liq[liq.index >= now - pd.Timedelta(days=KEEP_DAYS)]
    out = pd.DataFrame({"t": _ts(liq.index), "long_liq_usd": liq["long_liq_usd"].round(0).values,
                        "short_liq_usd": liq["short_liq_usd"].round(0).values})
    out.to_csv(d / LIQ_FILE, index=False)


def load_json(d: Path, name: str):
    p = Path(d) / name
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except ValueError:
        return None


def save_json(d: Path, name: str, obj):
    Path(d).mkdir(parents=True, exist_ok=True)
    (Path(d) / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
