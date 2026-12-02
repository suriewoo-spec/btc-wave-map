"""Bar-by-bar 1h backtest of wave setups, using 4h/daily counts as known at the time.

Timing: a 4h count snapshot for 4h bar k becomes usable at the close of the 1h bar that
ends at the same moment. Triggers are evaluated on 1h CLOSES; entries execute at the NEXT
1h bar OPEN. Stops/TPs are checked on 1h high/low; if stop and target are both inside one
bar the stop is assumed first (conservative). Gaps fill at the open.

Costs: taker fee 0.05% + slippage 0.02% per side (on the notional of each exiting part),
actual Binance funding at every 8h stamp the position is held through.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .setups import line_value, setups_from_counts
from .zigzag import atr_log, zigzag

FEE = 0.0005
SLIP = 0.0002
SIDE = FEE + SLIP
MAX_HOLD = 24 * 30  # 30 days, fixed
MIN_RR = 1.0        # skip entry if reward to TP2 < 1x risk (price already ran away). fixed.
SETUPS = ("S1", "S2", "S3", "S4")


@dataclass
class Market:
    h1: pd.DataFrame
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    cumF: np.ndarray      # cumulative funding rate by 1h bar open time
    k4_of: np.ndarray     # latest closed 4h bar index usable at close of 1h bar j (-1 none)
    x4: np.ndarray        # fractional 4h-bar time coordinate of 1h bar j's close
    d_of: np.ndarray      # latest closed daily bar usable at close of 1h bar j
    piv_hi: np.ndarray    # last confirmed 1h minor pivot high known at close of j
    piv_lo: np.ndarray


def build_market(h1, h4, d1, funding) -> Market:
    t1 = h1.index.values.astype("datetime64[ns]").astype(np.int64)
    close1 = t1 + 3600 * 10**9
    t4 = h4.index.values.astype("datetime64[ns]").astype(np.int64)
    close4 = t4 + 4 * 3600 * 10**9
    k4_of = np.searchsorted(close4, close1, side="right") - 1
    # fractional 4h coordinate (position of 1h close inside the 4h index)
    pos = np.searchsorted(t4, close1, side="right") - 1
    pos = np.clip(pos, 0, len(t4) - 1)
    x4 = pos + (close1 - t4[pos]) / (4 * 3600 * 10**9)
    td = d1.index.values.astype("datetime64[ns]").astype(np.int64)
    d_of = np.searchsorted(td + 86400 * 10**9, close1, side="right") - 1
    # funding: rate at stamp time tau is paid by positions held at tau
    f = funding["rate"].reindex(h1.index).fillna(0.0).values
    cumF = np.cumsum(f)
    # 1h minor pivots (fixed sensitivity, not tuned)
    hl, ll = np.log(h1["high"].values), np.log(h1["low"].values)
    z = zigzag(hl, ll, 3.0 * atr_log(h1, 30))
    piv_hi = np.full(len(h1), np.nan)
    piv_lo = np.full(len(h1), np.nan)
    last_hi = last_lo = np.nan
    kp = 0
    order = np.argsort(z.piv_known, kind="stable")
    for j in range(len(h1)):
        while kp < len(order) and z.piv_known[order[kp]] <= j:
            q = order[kp]
            if z.piv_type[q] > 0:
                last_hi = math.exp(z.piv_price[q])
            else:
                last_lo = math.exp(z.piv_price[q])
            kp += 1
        piv_hi[j], piv_lo[j] = last_hi, last_lo
    return Market(h1, h1["open"].values, h1["high"].values, h1["low"].values, h1["close"].values,
                  cumF, k4_of, x4, d_of, piv_hi, piv_lo)


def simulate_trade(m: Market, e, d, stop, tp1, tp2, be=False):
    """Enter at open of bar e. Half off at TP1, rest at TP2/stop/time. Returns dict or None."""
    n = len(m.o)
    if e >= n:
        return None
    entry = m.o[e]
    if d * (entry - stop) <= 0 or d * (tp1 - entry) <= 0:
        return None
    end = min(e + MAX_HOLD, n - 1)
    H, L = m.h[e:end + 1], m.l[e:end + 1]
    adv = L if d > 0 else H
    fav = H if d > 0 else L
    hit = lambda arr, lvl, side: np.nonzero((arr <= lvl) if side < 0 else (arr >= lvl))[0]
    s_idx = hit(adv, stop, -d)
    t1_idx = hit(fav, tp1, d)
    i_s = s_idx[0] if len(s_idx) else None
    i_1 = t1_idx[0] if len(t1_idx) else None
    parts = []  # (size, exit price, bar)

    def px(level, j, adverse):
        o = m.o[e + j]
        if adverse:  # gap through stop -> fill at open
            return o if d * (o - level) < 0 else level
        return o if d * (o - level) > 0 else level

    if i_1 is None or (i_s is not None and i_s <= i_1):
        if i_s is not None:
            parts.append((1.0, px(stop, i_s, True), e + i_s))
        else:
            parts.append((1.0, m.c[end], end))
    else:
        parts.append((0.5, px(tp1, i_1, False), e + i_1))
        stop2 = entry if be else stop
        rest_adv = hit(adv[i_1 + 1:], stop2, -d)
        rest_fav = hit(fav[i_1:], tp2, d)
        j_s = rest_adv[0] + i_1 + 1 if len(rest_adv) else None
        j_2 = rest_fav[0] + i_1 if len(rest_fav) else None
        if j_2 is not None and (j_s is None or j_2 < j_s):
            parts.append((0.5, px(tp2, j_2, False), e + j_2))
        elif j_s is not None:
            parts.append((0.5, px(stop2, j_s, True), e + j_s))
        else:
            parts.append((0.5, m.c[end], end))
    pnl = 0.0
    part_pnls = []
    for size, xp, xb in parts:
        gross = d * (xp / entry - 1)
        fund = -d * (m.cumF[xb] - m.cumF[e])
        part_pnls.append((size, gross - 2 * SIDE + fund, xb))
        pnl += size * (gross - 2 * SIDE + fund)
    exit_bar = max(b for _, _, b in parts)
    # MAE over the whole holding period (conservative for the leverage/liquidation sim)
    mae = (entry - L[: exit_bar - e + 1].min()) / entry if d > 0 else (H[: exit_bar - e + 1].max() - entry) / entry
    risk = abs(entry - stop) / entry
    return dict(entry_bar=e, exit_bar=exit_bar, dir=d, entry=entry, stop=stop, tp1=tp1, tp2=tp2,
                pnl=pnl, R=pnl / risk, risk=risk, mae=max(0.0, mae), parts=part_pnls,
                tp1_dist=abs(tp1 / entry - 1), tp2_dist=abs(tp2 / entry - 1), be=be)


def _trigger(m: Market, j, s):
    d = s["dir"]
    cl = m.c[j]
    if s["trig"] == "pivot":
        lvl = m.piv_hi[j] if d > 0 else m.piv_lo[j]
        return not np.isnan(lvl) and d * (cl - lvl) > 0
    x = m.x4[j]
    if s["deadline"] is not None and x > s["deadline"] + 1:
        return False
    lv = math.exp(line_value(s["line"], x))
    return d * (cl - lv) > 0


def run(m: Market, snaps4, dtrend, j0, j1, cfg, mode="single"):
    """Backtest 1h bars [j0, j1). mode: 'single' -> dict setup->trades for S1..S4 separately;
    'combined' -> one position at a time over S1-S4; 'consensus' -> S5 (filtered, BE mgmt)."""
    max_stop = cfg["max_stop"]
    X = cfg.get("X", 0)
    names = SETUPS if mode == "single" else ("ALL",)
    busy_until = {n: -1 for n in names}
    traded = set()
    trades = {n: [] for n in names}
    armed = []
    last_k4 = -1
    for j in range(j0, min(j1, len(m.c) - 1)):
        k4 = m.k4_of[j]
        if k4 != last_k4 and k4 >= 0:
            last_k4 = k4
            di = m.d_of[j]
            dt = int(dtrend[di]) if di >= 0 else 0
            armed = setups_from_counts(snaps4[k4], k4, dt, cfg) if snaps4[k4] else []
        if not armed:
            continue
        for s in armed:
            name = s["setup"] if mode == "single" else "ALL"
            if j < busy_until[name] or s["key"] in traded:
                continue
            if mode == "consensus" and s["consensus"] < X:
                continue
            if not _trigger(m, j, s):
                continue
            e = j + 1
            entry = m.o[e]
            d = s["dir"]
            stop = s["stop"]
            if d * (entry - stop) <= 0 or d * (s["tp1"] - entry) <= 0:
                continue
            stop = stop if abs(entry - stop) / entry <= max_stop else entry * (1 - d * max_stop)
            if d * (s["tp2"] - entry) < MIN_RR * abs(entry - stop):
                continue
            tr = simulate_trade(m, e, d, stop, s["tp1"], s["tp2"], be=(mode == "consensus"))
            if tr is None:
                continue
            tr.update(setup=s["setup"], key=s["key"], consensus=s["consensus"], pattern=s["count"].sub)
            trades[name].append(tr)
            traded.add(s["key"])
            busy_until[name] = tr["exit_bar"] + 1
    return trades


# --------------------------------------------------------------------------- metrics
def equity_curve(m: Market, trades, j0, j1, lev=1.0):
    """Mark-to-market equity per 1h bar (compounding, notional = lev x equity)."""
    eq = np.ones(j1 - j0)
    inpos = np.zeros(j1 - j0, dtype=bool)
    level = 1.0
    last = j0
    for tr in trades:
        e, x = tr["entry_bar"], tr["exit_bar"]
        if e >= j1:
            break
        eq[last - j0:e - j0] = level
        xe = min(x, j1 - 1)
        seg = slice(e - j0, xe - j0 + 1)
        bars = np.arange(e, xe + 1)
        cl = m.c[e:xe + 1]
        unreal = tr["dir"] * (cl / tr["entry"] - 1) - SIDE
        parts = tr.get("parts") or [(1.0, tr["pnl"], x)]
        val = np.zeros(len(bars))
        remaining = np.ones(len(bars))
        for size, ppnl, xb in parts:
            done = bars >= xb
            val += np.where(done, size * ppnl, 0.0)
            remaining -= np.where(done, size, 0.0)
        eq[seg] = level * (1 + lev * (val + remaining * unreal))
        inpos[seg] = True
        level *= (1 + lev * tr["pnl"])
        level = max(level, 0.0)
        last = min(x, j1 - 1) + 1
    eq[last - j0:] = level
    return eq, inpos


def metrics(m: Market, trades, j0, j1):
    n = len(trades)
    years = (j1 - j0) / (24 * 365.25)
    if n == 0:
        return dict(trades=0, win_rate=np.nan, avg_R=np.nan, exp_pct=np.nan, pf=np.nan, maxdd=0.0,
                    cagr=0.0, sharpe=np.nan, max_lose_streak=0, exposure=0.0, total=0.0)
    pnl = np.array([t["pnl"] for t in trades])
    R = np.array([t["R"] for t in trades])
    eq, inpos = equity_curve(m, trades, j0, j1)
    peak = np.maximum.accumulate(eq)
    dd = float((1 - eq / peak).max())
    total = float(eq[-1] - 1)
    cagr = float(eq[-1] ** (1 / years) - 1) if eq[-1] > 0 else -1.0
    daily = eq[::24]
    rets = np.diff(daily) / daily[:-1]
    sharpe = float(rets.mean() / rets.std() * math.sqrt(365)) if rets.std() > 0 else np.nan
    streak = best = 0
    for x in pnl:
        streak = streak + 1 if x <= 0 else 0
        best = max(best, streak)
    gains, losses = pnl[pnl > 0].sum(), -pnl[pnl <= 0].sum()
    return dict(trades=n, win_rate=float((pnl > 0).mean()), avg_R=float(R.mean()), exp_pct=float(pnl.mean()),
                pf=float(gains / losses) if losses > 0 else np.inf, maxdd=dd, cagr=cagr, sharpe=sharpe,
                max_lose_streak=best, exposure=float(inpos.mean()), total=total)


def leverage_sim(trades, years, levs=(1, 3, 5, 10), mm=0.004, n_boot=2000, seed=7):
    """Isolated margin, whole equity as margin, notional = lev x equity. A trade whose MAE
    reaches the liquidation distance (1/lev - mm) wipes the margin. Ruin = equity <= 10%."""
    out = {}
    rng = np.random.default_rng(seed)
    pnl = np.array([t["pnl"] for t in trades])
    mae = np.array([t["mae"] for t in trades])
    for L in levs:
        liq = mae >= (1 / L - mm)
        r = np.where(liq, -1.0, np.maximum(L * pnl, -1.0))
        eq = np.cumprod(1 + r) if len(r) else np.array([1.0])
        peak = np.maximum.accumulate(np.concatenate([[1.0], eq]))
        dd = float((1 - np.concatenate([[1.0], eq]) / peak).max())
        final = float(eq[-1])
        ruin = 0.0
        if len(r):
            idx = rng.integers(0, len(r), size=(n_boot, len(r)))
            paths = np.cumprod(1 + r[idx], axis=1)
            ruin = float((paths.min(axis=1) <= 0.10).mean())
        out[L] = dict(final=final, cagr=(final ** (1 / years) - 1) if final > 0 else -1.0, maxdd=dd,
                      liquidations=int(liq.sum()), ruin_prob=ruin)
    return out


def random_control(m: Market, trades, j0, j1, runs=300, seed=11):
    """Random entries with the same trade count, directions and stop/TP distances (and the
    same management). Returns (distribution of mean pnl, percentile of actual)."""
    if not trades:
        return np.array([]), np.nan
    rng = np.random.default_rng(seed)
    actual = np.mean([t["pnl"] for t in trades])
    dist = np.empty(runs)
    lo_, hi_ = j0, max(j0 + 1, min(j1, len(m.o) - 2) - 1)
    for r in range(runs):
        vals = []
        for t in trades:
            for _ in range(20):
                e = int(rng.integers(lo_, hi_))
                en = m.o[e]
                d = t["dir"]
                res = simulate_trade(m, e, d, en * (1 - d * t["risk"]), en * (1 + d * t["tp1_dist"]),
                                     en * (1 + d * t["tp2_dist"]), be=t["be"])
                if res is not None:
                    vals.append(res["pnl"])
                    break
        dist[r] = np.mean(vals)
    pct = float((dist < actual).mean() * 100)
    return dist, pct


def ema_cross(m: Market, h4: pd.DataFrame, j0, j1):
    """4h EMA20/50 stop-and-reverse reference, signal at 4h close, fill next 1h open."""
    c4 = h4["close"]
    e20, e50 = c4.ewm(span=20, adjust=False).mean().values, c4.ewm(span=50, adjust=False).mean().values
    sig = np.sign(e20 - e50)
    trades = []
    pos, ebar, epx = 0, None, None
    last_k4 = -1
    for j in range(j0, min(j1, len(m.c) - 1)):
        k4 = m.k4_of[j]
        if k4 == last_k4 or k4 < 50:
            continue
        last_k4 = k4
        s = int(sig[k4])
        if s != 0 and s != pos:
            e = j + 1
            px = m.o[e]
            if pos != 0:
                pnl = pos * (px / epx - 1) - 2 * SIDE - pos * (m.cumF[e] - m.cumF[ebar])
                trades.append(dict(entry_bar=ebar, exit_bar=e, dir=pos, entry=epx, pnl=pnl, R=np.nan, risk=np.nan,
                                   mae=_mae(m, ebar, e, pos, epx)))
            pos, ebar, epx = s, e, px
    if pos != 0:
        e = min(j1, len(m.c)) - 1
        px = m.c[e]
        trades.append(dict(entry_bar=ebar, exit_bar=e, dir=pos, entry=epx,
                           pnl=pos * (px / epx - 1) - 2 * SIDE - pos * (m.cumF[e] - m.cumF[ebar]), R=np.nan,
                           risk=np.nan, mae=_mae(m, ebar, e, pos, epx)))
    return trades


def _mae(m, e, x, d, entry):
    if d > 0:
        return max(0.0, (entry - m.l[e:x + 1].min()) / entry)
    return max(0.0, (m.h[e:x + 1].max() - entry) / entry)
