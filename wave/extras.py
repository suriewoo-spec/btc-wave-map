"""Post-holdout additions (TRAIN-tuned, evaluated on TRAIN + the contaminated 2023+ period
ONLY; the 2014-2019 holdout was already used and is NOT re-run with these):

1. dynamic invalidation exit: after entry, at every 4h close the originating count is looked
   up again; if it is gone, exit at the next 1h open. Two modes:
     'rule' - gone from the FULL ranked list (rules now reject it / structure changed)
     'topk' - dropped out of the top-K snapshot
   A count 'continues' if a count of the same family exists whose points start with the
   originating count's fixed points (a live wave-3 count that grows into wave 4 is fine).
   The price stop stays.
2. volume profile (매물대) from 1h volume of the last `vp_days` days BEFORE the entry bar:
   log-price bins (0.5%), each bar's volume spread evenly over its high-low range. POC,
   70% value area, HVN = bins >= 1.5x mean of non-empty bins that are local maxima (3-bin
   smoothing), strong HVN = >= 2.5x mean. Uses:
     tp   - TP1/TP2 moved to just before the first HVN/POC in trade direction if closer
     stop - stop moved just beyond the nearest HVN behind entry if within max_stop
     filt - skip if a strong HVN lies between entry and TP1 within filt_x * risk
"""
from __future__ import annotations

import math

import numpy as np

from .backtest import MAX_HOLD, MIN_RR, SETUPS, Market, _trigger
from .setups import setups_from_counts

BIN = math.log(1.005)
EPS = 0.002


# ------------------------------------------------------------------ volume profile
def volume_profile(m: Market, vol: np.ndarray, j, days):
    a = max(0, j - days * 24)
    if j - a < 24:
        return None
    lo, hi, v = np.log(m.l[a:j]), np.log(m.h[a:j]), vol[a:j]
    b0 = math.floor(lo.min() / BIN)
    nb = int(math.floor(hi.max() / BIN)) - b0 + 1
    prof = np.zeros(nb)
    i0 = np.floor(lo / BIN).astype(int) - b0
    i1 = np.floor(hi / BIN).astype(int) - b0
    for s, e, vv in zip(i0, i1, v):
        prof[s:e + 1] += vv / (e - s + 1)
    sm = np.convolve(prof, np.ones(3) / 3, mode="same")
    nz = sm[sm > 0]
    mean = nz.mean() if len(nz) else 0
    poc = int(np.argmax(sm))
    # value area 70% grown around the POC
    order, tot, acc, va = np.argsort(-prof), prof.sum(), 0.0, []
    for k in order:
        va.append(k); acc += prof[k]
        if acc >= 0.7 * tot:
            break
    peaks = [k for k in range(1, nb - 1) if sm[k] >= sm[k - 1] and sm[k] >= sm[k + 1] and sm[k] >= 1.5 * mean]
    price = lambda k: math.exp((b0 + k + 0.5) * BIN)
    return dict(poc=price(poc), val=price(min(va)), vah=price(max(va)),
                hvn=[(price(k), sm[k] / mean) for k in peaks], b0=b0, sm=sm, mean=mean, price=price)


def apply_vp(vp, d, entry, stop, tp1, tp2, max_stop, opts):
    """Returns (stop, tp1, tp2, skip:boolean)."""
    if vp is None:
        return stop, tp1, tp2, False
    risk = abs(entry - stop)
    nodes = sorted(set([(vp["poc"], 99.0)] + vp["hvn"]), key=lambda x: d * (x[0] - entry))
    ahead = [(p, s) for p, s in nodes if d * (p - entry) > 0.5 * risk]
    behind = [(p, s) for p, s in nodes if d * (p - entry) < 0]
    if opts.get("filt"):
        x = opts.get("filt_x", 1.0)
        if any(s >= 2.5 and d * (p - entry) < min(x * risk, d * (tp1 - entry)) for p, s in ahead):
            return stop, tp1, tp2, True
    if opts.get("tp") and ahead:
        p = ahead[0][0] * (1 - d * EPS)
        if d * (p - tp1) < 0:
            tp1 = p
        elif d * (p - tp2) < 0:
            tp2 = p
    if opts.get("stop") and behind:
        p = max(behind, key=lambda x: d * (x[0] - entry))[0] * (1 - d * EPS)  # nearest behind
        if abs(entry - p) / entry <= max_stop:
            stop = p
    return stop, tp1, tp2, False


# ------------------------------------------------------------------ dynamic exit
def _fixed(c):
    return (c.kind, tuple(c.idx[:-1]) if c.live else tuple(c.idx))


def _continues(fixed, counts):
    kind, pts = fixed
    n = len(pts)
    return any(c.kind == kind and tuple(c.idx[:n]) == pts for c in counts)


def simulate_ext(m: Market, e, d, stop, tp1, tp2, be, forced):
    """Like backtest.simulate_trade; additionally exits everything left at the OPEN of bar
    `forced` (dynamic invalidation). Stop-first within a bar, gaps at open."""
    n = len(m.o)
    entry = m.o[e]
    end = min(e + MAX_HOLD, n - 1)
    if forced is not None:
        end = min(end, forced)
    parts, rem, st, tp1d = [], 1.0, stop, False
    for j in range(e, end + 1):
        o, h, l = m.o[j], m.h[j], m.l[j]
        if forced is not None and j == forced:
            parts.append((rem, o, j)); rem = 0; break
        adv = (l <= st) if d > 0 else (h >= st)
        if adv and not (tp1d and j == tp1_bar):
            px = o if d * (o - st) < 0 else st
            parts.append((rem, px, j)); rem = 0; break
        fav1 = (h >= tp1) if d > 0 else (l <= tp1)
        if not tp1d and fav1:
            parts.append((0.5, o if d * (o - tp1) > 0 else tp1, j)); rem = 0.5; tp1d = True; tp1_bar = j
            st = entry if be else stop
        if tp1d:
            fav2 = (h >= tp2) if d > 0 else (l <= tp2)
            if fav2:
                parts.append((rem, o if d * (o - tp2) > 0 else tp2, j)); rem = 0; break
    if rem > 0:
        parts.append((rem, m.c[end], end))
    from .backtest import SIDE
    pnl, pp = 0.0, []
    for size, xp, xb in parts:
        fund = -d * (m.cumF[xb] - m.cumF[e])
        r = d * (xp / entry - 1) - 2 * SIDE + fund
        pp.append((size, r, xb)); pnl += size * r
    xb = max(b for _, _, b in parts)
    seg = slice(e, xb + 1)
    mae = (entry - m.l[seg].min()) / entry if d > 0 else (m.h[seg].max() - entry) / entry
    risk = abs(entry - stop) / entry
    return dict(entry_bar=e, exit_bar=xb, dir=d, entry=entry, stop=stop, tp1=tp1, tp2=tp2, pnl=pnl, R=pnl / risk,
                risk=risk, mae=max(0.0, mae), parts=pp, tp1_dist=abs(tp1 / entry - 1), tp2_dist=abs(tp2 / entry - 1),
                be=be, forced=forced is not None and xb == forced)


class FullLists:
    """Full ranked count lists at 4h bars, computed on demand (for the 'rule' exit mode)."""

    def __init__(self, counter, N, K=5):
        self.cv, self.N, self.K, self.memo = counter, N, K, {}

    def at(self, k):
        if k not in self.memo:
            self.memo[k] = self.cv.top_counts(k, N=self.N, K=self.K)[1]
        return self.memo[k]


def forced_exit_bar(m, snaps4, count, e, mode, full: FullLists | None):
    if mode in (None, "off"):
        return None
    fx = _fixed(count)
    last_k = m.k4_of[e - 1] if e > 0 else -1
    for j in range(e, min(e + MAX_HOLD, len(m.o) - 2)):
        k = m.k4_of[j]
        if k == last_k:
            continue
        last_k = k
        lst = full.at(k) if mode == "rule" else (snaps4[k] or [])
        if not _continues(fx, lst):
            return j + 1
    return None


def run_ext(m: Market, vol, snaps4, dtrend, j0, j1, cfg, mode="single", ext=None, full=None):
    """backtest.run with the optional extras. ext = dict(exit='off'|'rule'|'topk', vp_days,
    tp, stop, filt, filt_x)."""
    ext = ext or {}
    max_stop, X = cfg["max_stop"], cfg.get("X", 0)
    names = SETUPS if mode == "single" else ("ALL",)
    busy = {n: -1 for n in names}
    traded, trades = set(), {n: [] for n in names}
    armed, last_k4 = [], -1
    use_vp = any(ext.get(k) for k in ("tp", "stop", "filt"))
    for j in range(j0, min(j1, len(m.c) - 1)):
        k4 = m.k4_of[j]
        if k4 != last_k4 and k4 >= 0:
            last_k4 = k4
            di = m.d_of[j]
            armed = setups_from_counts(snaps4[k4], k4, int(dtrend[di]) if di >= 0 else 0, cfg) if snaps4[k4] else []
        for s in armed:
            name = s["setup"] if mode == "single" else "ALL"
            if j < busy[name] or s["key"] in traded:
                continue
            if mode == "consensus" and s["consensus"] < X:
                continue
            if not _trigger(m, j, s):
                continue
            e = j + 1
            entry, d, stop, tp1, tp2 = m.o[e], s["dir"], s["stop"], s["tp1"], s["tp2"]
            if d * (entry - stop) <= 0 or d * (tp1 - entry) <= 0:
                continue
            stop = stop if abs(entry - stop) / entry <= max_stop else entry * (1 - d * max_stop)
            if use_vp:
                vp = volume_profile(m, vol, e, ext.get("vp_days", 30))
                stop, tp1, tp2, skip = apply_vp(vp, d, entry, stop, tp1, tp2, max_stop, ext)
                if skip or d * (tp1 - entry) <= 0 or d * (entry - stop) <= 0:
                    continue
                if d * (tp2 - tp1) < 0:
                    tp2 = tp1
            if d * (tp2 - entry) < MIN_RR * abs(entry - stop):
                continue
            forced = forced_exit_bar(m, snaps4, s["count"], e, ext.get("exit"), full)
            tr = simulate_ext(m, e, d, stop, tp1, tp2, be=(mode == "consensus"), forced=forced)
            tr.update(setup=s["setup"], key=s["key"], consensus=s["consensus"], pattern=s["count"].sub)
            trades[name].append(tr)
            traded.add(s["key"])
            busy[name] = tr["exit_bar"] + 1
    return trades
