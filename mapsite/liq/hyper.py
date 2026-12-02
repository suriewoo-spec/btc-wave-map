"""Hyperliquid real positions: actual liquidation prices of BTC positions held by the top N
leaderboard addresses (NOT all of Hyperliquid, and Hyperliquid is only part of the market).

Addresses: unofficial leaderboard file (stats-data.hyperliquid.xyz, ~40 MB, ~47k rows), cached in
docs/liq_state/hl_addresses.json and refreshed at most once a day. Selection: half by account
value, half by 30-day volume (big idle accounts often hold no position), deduplicated, capped.
Rate limit: clearinghouseState weight 2, 1200 weight / min / IP -> we pace at ~8 calls / s max.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from .sources import UA, SourceError, hl_post

LEADERBOARD = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
MAX_ADDR = 500
REFRESH_S = 24 * 3600
PACE_S = 0.13
TIME_BUDGET_S = 240
LONG_TO = (58000, 55000, 50000)
SHORT_TO = (70000, 95000)


def select_addresses(rows: list[dict], n: int = MAX_ADDR) -> list[str]:
    def vlm(r):
        try:
            return float(dict(r.get("windowPerformances") or [])["month"]["vlm"])
        except (KeyError, TypeError, ValueError):
            return 0.0
    by_val = sorted(rows, key=lambda r: -float(r.get("accountValue") or 0))
    by_vlm = sorted(rows, key=lambda r: -vlm(r))
    out, seen = [], set()
    for a, b in zip(by_val, by_vlm):
        for r in (a, b):
            ad = r.get("ethAddress")
            if ad and ad not in seen:
                seen.add(ad)
                out.append(ad)
        if len(out) >= n:
            break
    return out[:n]


def addresses(state_dir: Path, now: float | None = None, n: int = MAX_ADDR) -> tuple[list[str], str]:
    p = Path(state_dir) / "hl_addresses.json"
    now = now or time.time()
    cached = None
    if p.exists():
        try:
            cached = json.loads(p.read_text())
        except ValueError:
            cached = None
    if cached and now - cached.get("t", 0) < REFRESH_S and cached.get("addresses"):
        return cached["addresses"][:n], "캐시"
    try:
        r = requests.get(LEADERBOARD, headers=UA, timeout=90)
        r.raise_for_status()
        rows = r.json().get("leaderboardRows") or []
        addr = select_addresses(rows, n)
        if not addr:
            raise SourceError("leaderboard empty")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(dict(t=int(now), n_rows=len(rows), addresses=addr)))
        return addr, "새로 받음"
    except (requests.RequestException, ValueError, SourceError) as e:
        if cached and cached.get("addresses"):
            return cached["addresses"][:n], f"캐시 (갱신 실패: {type(e).__name__})"
        raise SourceError(f"Hyperliquid leaderboard -> {e}") from e


def btc_positions(addrs: list[str], budget_s: float = TIME_BUDGET_S) -> tuple[list[dict], int]:
    """-> (BTC positions with a liquidation price, number of addresses actually queried)."""
    out, t0, n = [], time.time(), 0
    for ad in addrs:
        if time.time() - t0 > budget_s:
            break
        try:
            st = hl_post({"type": "clearinghouseState", "user": ad})
        except SourceError:
            continue
        n += 1
        for ap in st.get("assetPositions") or []:
            pos = ap.get("position") or {}
            if pos.get("coin") != "BTC" or pos.get("liquidationPx") in (None, ""):
                continue
            szi = float(pos.get("szi") or 0)
            if szi == 0:
                continue
            out.append(dict(side="long" if szi > 0 else "short", liq=float(pos["liquidationPx"]),
                            usd=abs(float(pos.get("positionValue") or 0)),
                            lev=(pos.get("leverage") or {}).get("value")))
        time.sleep(PACE_S)
    return out, n


def aggregate(positions: list[dict], price: float, bin_pct: float = 0.005, span: float = 0.6) -> dict:
    """Bins of actual liquidation notional (0.5% wide) within ±span of price + threshold sums."""
    import math
    bins: dict[int, list] = {}
    step = math.log1p(bin_pct)
    for p in positions:
        if not (price * (1 - span) <= p["liq"] <= price * (1 + span)):
            continue
        k = round(math.log(p["liq"] / price) / step)
        b = bins.setdefault(k, [0.0, 0.0])
        b[0 if p["side"] == "long" else 1] += p["usd"]
    rows = [[round(price * math.exp(k * step), 1), round(v[0]), round(v[1])] for k, v in sorted(bins.items())]

    def s(side, lo, hi):
        return round(sum(p["usd"] for p in positions if p["side"] == side and lo <= p["liq"] <= hi))
    longs = [p for p in positions if p["side"] == "long"]
    shorts = [p for p in positions if p["side"] == "short"]
    return dict(
        bins=rows, n_pos=len(positions), n_long=len(longs), n_short=len(shorts),
        long_usd=round(sum(p["usd"] for p in longs)), short_usd=round(sum(p["usd"] for p in shorts)),
        # cumulative: longs liquidated if price falls to X / shorts liquidated if price rises to Y
        long_to={str(x): s("long", x, price) for x in LONG_TO if x < price},
        short_to={str(y): s("short", price, y) for y in SHORT_TO if y > price},
    )
