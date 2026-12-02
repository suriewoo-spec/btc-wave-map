"""Daily-bar simulator for the daily+weekly wave strategy (report/dw_protocol.json).

Timing: daily count snapshot k = counts known at the close of day k. Weekly snapshot usable once
the week has closed at or before that daily close. Orders fill at the NEXT daily open. Stops and
targets are checked on daily high/low (stop first if both inside one day; gaps fill at the open).
Costs: SIDE per side on each exiting part, funding summed per UTC day (perp segment only).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ..patterns_v2 import CORRECTIVE_COMPLEX
from ..setups import line_value, setups_from_counts
from ..zigzag import atr_log, zigzag

SIDE = 0.0005 + 0.0002
MAX_HOLD_D = 180
MIN_RR = 1.0
PIV_MULT = 1.5        # daily minor pivot zigzag (trigger only), fixed
REGIME_CAP = 0.25     # C/D stop cap, fixed
CFG = {"corr_kinds": CORRECTIVE_COMPLEX}
DAY = pd.Timedelta("1D")
WEEK = pd.Timedelta("7D")


class DCtx:
    def __init__(self, d1: pd.DataFrame, w1: pd.DataFrame, snaps_d, snaps_w, fund: pd.DataFrame):
        self.d1, self.idx = d1, d1.index
        self.o, self.h, self.l, self.c = (d1[k].values.astype(float) for k in ("open", "high", "low", "close"))
        self.n = len(d1)
        self.sd, self.sw = snaps_d, snaps_w
        close_d = (d1.index + DAY).values.astype("datetime64[ns]").astype(np.int64)
        close_w = (w1.index + WEEK).values.astype("datetime64[ns]").astype(np.int64)
        self.w_of = np.searchsorted(close_w, close_d, side="right") - 1
        # daily funding (sum of stamps inside each UTC day); F[i] = sum f[0..i-1]
        if fund is not None and len(fund):
            f = fund["rate"].groupby(fund.index.floor("D")).sum().reindex(d1.index).fillna(0.0).values
        else:
            f = np.zeros(self.n)
        self.F = np.concatenate([[0.0], np.cumsum(f)])
        # daily minor pivots known at close of day k
        z = zigzag(np.log(d1["high"].values), np.log(d1["low"].values), PIV_MULT * atr_log(d1, 30))
        self.piv_hi = np.full(self.n, np.nan)
        self.piv_lo = np.full(self.n, np.nan)
        hi = lo = np.nan
        order = np.argsort(z.piv_known, kind="stable")
        kp = 0
        for j in range(self.n):
            while kp < len(order) and z.piv_known[order[kp]] <= j:
                q = order[kp]
                if z.piv_type[q] > 0:
                    hi = math.exp(z.piv_price[q])
                else:
                    lo = math.exp(z.piv_price[q])
                kp += 1
            self.piv_hi[j], self.piv_lo[j] = hi, lo

    # ------------------------------------------------------------------ helpers
    def wtop(self, k):
        w = self.w_of[k]
        if w < 0 or self.sw[w] is None or not self.sw[w]:
            return None
        return self.sw[w][0]

    def dtop(self, k):
        s = self.sd[k]
        return s[0] if s else None

    def regime(self, k):
        w, d = self.wtop(k), self.dtop(k)
        if w is None or d is None:
            return 0
        return d.next_dir if w.next_dir == d.next_dir else 0

    def fund(self, e, x, intraday=True):
        """funding pnl factor (to be multiplied by -dir) for a position opened at open of e and
        closed during/at close of day x (intraday=True) or at the open of day x (False)."""
        return self.F[x + 1] - self.F[e] if intraday else self.F[x] - self.F[e]


# ---------------------------------------------------------------------- trade simulation
def simulate(ctx: DCtx, e, d, stop, tp1, tp2, half=True, max_hold=MAX_HOLD_D, side=None):
    side = SIDE if side is None else side
    n = ctx.n
    if e >= n:
        return None
    entry = ctx.o[e]
    if d * (entry - stop) <= 0 or d * (tp1 - entry) <= 0 or d * (tp2 - entry) <= 0:
        return None
    end = min(e + max_hold - 1, n - 1)
    H, L, O = ctx.h[e:end + 1], ctx.l[e:end + 1], ctx.o[e:end + 1]
    adv = L if d > 0 else H
    fav = H if d > 0 else L
    hit = lambda arr, lvl, s: np.nonzero((arr <= lvl) if s < 0 else (arr >= lvl))[0]

    def px(level, j, adverse):
        o = O[j]
        if adverse:
            return o if d * (o - level) < 0 else level
        return o if d * (o - level) > 0 else level

    s_idx = hit(adv, stop, -d)
    i_s = s_idx[0] if len(s_idx) else None
    parts = []
    first_t = tp1 if half else tp2
    t_idx = hit(fav, first_t, d)
    i_t = t_idx[0] if len(t_idx) else None
    timed = end < e + max_hold - 1 and end == n - 1  # ran into data end
    if i_t is None or (i_s is not None and i_s <= i_t):
        if i_s is not None:
            parts.append((1.0, px(stop, i_s, True), e + i_s, "stop"))
        else:
            parts.append((1.0, ctx.c[end], end, "open" if timed else "time"))
    elif not half:
        parts.append((1.0, px(tp2, i_t, False), e + i_t, "tp2"))
    else:
        parts.append((0.5, px(tp1, i_t, False), e + i_t, "tp1"))
        rest_adv = hit(adv[i_t + 1:], stop, -d)
        rest_fav = hit(fav[i_t:], tp2, d)
        j_s = rest_adv[0] + i_t + 1 if len(rest_adv) else None
        j_2 = rest_fav[0] + i_t if len(rest_fav) else None
        if j_2 is not None and (j_s is None or j_2 < j_s):
            parts.append((0.5, px(tp2, j_2, False), e + j_2, "tp2"))
        elif j_s is not None:
            parts.append((0.5, px(stop, j_s, True), e + j_s, "stop"))
        else:
            parts.append((0.5, ctx.c[end], end, "open" if timed else "time"))
    pnl, pp = 0.0, []
    for size, xp, xb, why in parts:
        v = d * (xp / entry - 1) - 2 * side - d * ctx.fund(e, xb, True)
        pp.append((size, v, xb))
        pnl += size * v
    x = max(p[2] for p in parts)
    mae = (entry - L[: x - e + 1].min()) / entry if d > 0 else (H[: x - e + 1].max() - entry) / entry
    risk = abs(entry - stop) / entry
    return dict(entry_bar=e, exit_bar=x, dir=d, entry=entry, stop=stop, tp1=tp1, tp2=tp2, pnl=pnl, R=pnl / risk,
                risk=risk, mae=max(0.0, mae), parts=pp, exit_type=parts[-1][3], hold=x - e + 1, half=half,
                tp1_dist=abs(tp1 / entry - 1), tp2_dist=abs(tp2 / entry - 1))


def _weekly_tp2(w, d, tp1, tp2):
    if w is None:
        return tp2
    cands = [math.exp(v) for _, v in w.targets if d * (math.exp(v) - tp1) > 0]
    if not cands:
        return tp2
    return min(cands, key=lambda t: abs(math.log(t) - math.log(tp2)))


def armed_setups(ctx: DCtx, k, weekly: bool):
    counts = ctx.sd[k]
    if not counts:
        return [], 0
    w = ctx.wtop(k)
    wdir = w.next_dir if w is not None else 0
    if weekly:
        if wdir == 0:
            return [], wdir
        ss = [s for s in setups_from_counts(counts, k, wdir, CFG) if s["dir"] == wdir]
    else:
        a = {s["setup"]: s for s in setups_from_counts(counts, k, 1, CFG)}
        b = {s["setup"]: s for s in setups_from_counts(counts, k, -1, CFG)}
        for name, s in b.items():
            if name not in a or (name == "S2" and s["rank"] < a[name]["rank"]):
                a[name] = s
        ss = list(a.values())
    return ss, wdir


def triggered(ctx: DCtx, k, s):
    d, cl = s["dir"], ctx.c[k]
    if s["trig"] == "pivot":
        lvl = ctx.piv_hi[k] if d > 0 else ctx.piv_lo[k]
        return not np.isnan(lvl) and d * (cl - lvl) > 0
    x = k + 1
    if s["deadline"] is not None and x > s["deadline"] + 1:
        return False
    return d * (cl - math.exp(line_value(s["line"], x))) > 0


def run_setups(ctx: DCtx, j0, j1, P, weekly: bool, busy0=-1, side=None):
    """Entries at daily opens in [j0, j1). P: max_stop, half_tp1."""
    trades, traded, busy = [], set(), busy0
    for k in range(max(j0 - 1, 0), min(j1 - 1, ctx.n - 1)):
        if k < busy:
            continue
        ss, wdir = armed_setups(ctx, k, weekly)
        for s in sorted(ss, key=lambda s: s["rank"]):
            if s["key"] in traded or not triggered(ctx, k, s):
                continue
            e = k + 1
            entry, d = ctx.o[e], s["dir"]
            stop = s["stop"]
            if d * (entry - stop) <= 0 or d * (s["tp1"] - entry) <= 0:
                continue
            if abs(entry - stop) / entry > P["max_stop"]:
                stop = entry * (1 - d * P["max_stop"])
            tp2 = _weekly_tp2(ctx.wtop(k), d, s["tp1"], s["tp2"])
            if d * (tp2 - entry) < MIN_RR * abs(entry - stop):
                continue
            tr = simulate(ctx, e, d, stop, s["tp1"], tp2, half=P["half_tp1"], side=side)
            if tr is None:
                continue
            c = s["count"]
            tr.update(setup=s["setup"], pattern=c.sub, wdir=wdir, key=s["key"])
            trades.append(tr)
            traded.add(s["key"])
            busy = tr["exit_bar"]
            break
    return trades


def run_regime(ctx: DCtx, j0, j1, long_only=False, side=None):
    """Regime C (long_only=False) / D. Entries in [j0, j1); positions still open at j1 are closed
    at the close of day j1-1 (marked 'open' if j1 is the data end)."""
    side = SIDE if side is None else side
    trades = []
    pos = None   # dict(e, d, entry, stop)
    blocked = None
    j1 = min(j1, ctx.n)

    def close(i, xp, intraday, why):
        d, e, en = pos["d"], pos["e"], pos["entry"]
        xb = i if intraday else i - 1
        pnl = d * (xp / en - 1) - 2 * side - d * ctx.fund(e, i, intraday)
        sl = slice(e, xb + 1)
        mae = (en - ctx.l[sl].min()) / en if d > 0 else (ctx.h[sl].max() - en) / en
        trades.append(dict(entry_bar=e, exit_bar=xb, dir=d, entry=en, stop=pos["stop"], pnl=pnl,
                           R=pnl / pos["risk"], risk=pos["risk"], mae=max(0.0, mae), parts=[(1.0, pnl, xb)],
                           exit_type=why, hold=xb - e + 1, exit_px=xp, exit_open=not intraday))

    for i in range(max(j0, 1), j1):
        reg = ctx.regime(i - 1)
        if long_only:
            reg = max(reg, 0)
        if blocked is not None and reg != blocked:
            blocked = None
        tgt = 0 if blocked is not None else reg
        # open of day i
        if pos is not None and pos["d"] != tgt:
            close(i, ctx.o[i], False, "regime")
            pos = None
        if pos is None and tgt != 0:
            en, d = ctx.o[i], tgt
            dc = ctx.dtop(i - 1)
            inv = math.exp(dc.invalidation) if dc is not None else None
            if inv is not None and d * (en - inv) > 0 and abs(en - inv) / en <= REGIME_CAP:
                stop = inv
            else:
                stop = en * (1 - d * REGIME_CAP)
            pos = dict(e=i, d=d, entry=en, stop=stop, risk=abs(en - stop) / en)
        # intraday stop
        if pos is not None:
            d, st = pos["d"], pos["stop"]
            if (d > 0 and ctx.l[i] <= st) or (d < 0 and ctx.h[i] >= st):
                o = ctx.o[i]
                xp = o if d * (o - st) < 0 else st
                close(i, xp, True, "stop")
                pos = None
                blocked = reg
    if pos is not None:
        close(j1 - 1, ctx.c[j1 - 1], True, "open" if j1 == ctx.n else "end")
    return trades


# ---------------------------------------------------------------------- metrics
def equity(ctx: DCtx, trades, a, b, lev=1.0, side=None):
    """Daily-close mark-to-market equity over days [a, b)."""
    side = SIDE if side is None else side
    eq = np.ones(b - a)
    level, last = 1.0, a
    for t in trades:
        e, x = t["entry_bar"], t["exit_bar"]
        if e >= b:
            break
        eq[max(last, a) - a:max(e, a) - a] = level
        xe = min(x, b - 1)
        days = np.arange(e, xe + 1)
        unreal = t["dir"] * (ctx.c[e:xe + 1] / t["entry"] - 1) - side
        val = np.zeros(len(days))
        rem = np.ones(len(days))
        for size, pp, xb in t["parts"]:
            done = days >= xb
            val += np.where(done, size * pp, 0.0)
            rem -= np.where(done, size, 0.0)
        eq[e - a:xe - a + 1] = level * (1 + lev * (val + rem * unreal))
        level = max(0.0, level * (1 + lev * t["pnl"]))
        last = xe + 1
    eq[last - a:] = level
    return eq


def stats(ctx: DCtx, trades, a, b, side=None):
    years = (b - a) / 365.25
    n = len(trades)
    if n == 0:
        return dict(trades=0, win=float("nan"), exp=float("nan"), pf=float("nan"), maxdd=0.0, total=0.0, cagr=0.0,
                    sharpe=float("nan"), avg_hold=float("nan"), exposure=0.0, longs=0, shorts=0)
    pnl = np.array([t["pnl"] for t in trades])
    eq = equity(ctx, trades, a, b, side=side)
    dd = float((1 - eq / np.maximum.accumulate(eq)).max())
    r = np.diff(eq) / eq[:-1]
    g, l = pnl[pnl > 0].sum(), -pnl[pnl <= 0].sum()
    held = sum(min(t["exit_bar"], b - 1) - t["entry_bar"] + 1 for t in trades)
    return dict(trades=n, win=float((pnl > 0).mean()), exp=float(pnl.mean()), pf=float(g / l) if l > 0 else float("inf"),
                maxdd=dd, total=float(eq[-1] - 1), cagr=float(eq[-1] ** (1 / years) - 1) if eq[-1] > 0 else -1.0,
                sharpe=float(r.mean() / r.std() * math.sqrt(365)) if r.std() > 0 else float("nan"),
                avg_hold=float(np.mean([t["hold"] for t in trades])), exposure=float(held / (b - a)),
                longs=int(sum(t["dir"] > 0 for t in trades)), shorts=int(sum(t["dir"] < 0 for t in trades)))


def random_setups(ctx: DCtx, trades, a, b, rng, side=None):
    """one MC draw: mean pnl of random re-entries (same dir, distances, management)."""
    vals = []
    for t in trades:
        for _ in range(30):
            e = int(rng.integers(a, max(a + 1, b - 1)))
            en, d = ctx.o[e], t["dir"]
            res = simulate(ctx, e, d, en * (1 - d * t["risk"]), en * (1 + d * t["tp1_dist"]),
                           en * (1 + d * t["tp2_dist"]), half=t["half"], side=side)
            if res is not None:
                vals.append(res["pnl"]); break
    return vals


def random_regime(ctx: DCtx, trades, a, b, rng, side=None):
    side = SIDE if side is None else side
    vals = []
    for t in trades:
        H = t["hold"]
        hi = max(a + 1, min(b, ctx.n - H - 1))
        e = int(rng.integers(a, hi))
        en, d = ctx.o[e], t["dir"]
        st = en * (1 - d * t["risk"])
        x, xp, intraday = None, None, False
        for i in range(e, min(e + H, ctx.n)):
            if (d > 0 and ctx.l[i] <= st) or (d < 0 and ctx.h[i] >= st):
                o = ctx.o[i]
                x, xp, intraday = i, (o if d * (o - st) < 0 else st), True
                break
        if x is None:
            x = min(e + H, ctx.n - 1)
            xp, intraday = ctx.o[x], False
        vals.append(d * (xp / en - 1) - 2 * side - d * ctx.fund(e, x, intraday))
    return vals
