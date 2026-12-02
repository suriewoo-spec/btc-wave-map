"""Estimated liquidation heatmap (research: 파동카운팅_조사/liquidation_map.md §2).

For every hourly bar t and every venue with OI data:
  1. new notional N = OI_t - OI_prev (only if > 0; gaps up to MAX_GAP_H hours allowed, e.g. the
     4-hourly Hyperliquid snapshots)
  2. entry price P = typical price (H+L+C)/3 of bar t
  3. long share s = taker buy ratio clamped to 0.3..0.7 (unknown -> 0.55 up bar / 0.45 down bar);
     longs N*s, shorts N*(1-s)
  4. leverage tiers 5/10/20/25/50/100x with weights LEV, maintenance margin MMR
     long liq = P*(1 - 1/L + MMR), short liq = P*(1 + 1/L - MMR), added to 0.1% log-price bins
  5. OI decrease: that venue's levels shrink proportionally (1 - |dOI|/OI_prev)
  6. decay: half-life HALF_LIFE_D days
  7. touched = liquidated: bar low <= long level -> removed; bar high >= short level -> removed
Clusters: bins smoothed over ±0.5%, greedy peaks, top 3 above (short liquidations) / below (long).
Estimates only: real leverage, margin mode, partial liquidation and hedges are unknown.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

LEV = {5: 0.10, 10: 0.25, 20: 0.20, 25: 0.15, 50: 0.20, 100: 0.10}
MMR = 0.005
BIN = 0.001
STEP = math.log1p(BIN)
HALF_LIFE_D = 10.0
DAYS = 90
CLAMP = (0.3, 0.7)
MAX_GAP_H = 6
WIN = 0.005  # cluster half-width (±0.5%)
MAX_W_BINS = 13  # merged cluster at most ~1.3% wide
SPAN = (0.15, 0.30)
WARMUP_D = 21
SPIKE_Q = 0.90


def usd_ko(x) -> str:
    if x is None:
        return "-"
    x = float(x)
    if abs(x) >= 1e8:
        return f"${x / 1e8:,.1f}억"
    if abs(x) >= 1e4:
        return f"${x / 1e4:,.0f}만"
    return f"${x:,.0f}"


class Grid:
    def __init__(self, lo: float, hi: float):
        self.k0 = int(math.floor(math.log(lo) / STEP))
        self.n = int(math.ceil(math.log(hi) / STEP)) - self.k0 + 1
        self.prices = np.exp((np.arange(self.n) + self.k0) * STEP)

    def idx(self, p):
        return np.clip(np.floor(np.log(p) / STEP + 0.5).astype(int) - self.k0, 0, self.n - 1)


def _venue_deltas(df: pd.DataFrame, index: pd.DatetimeIndex) -> pd.DataFrame:
    """Per bar: oi_prev, d_oi, buy_ratio (NaN where unknown)."""
    v = df[["oi_usd", "buy_ratio"]].dropna(subset=["oi_usd"]).sort_index()
    v = v[~v.index.duplicated(keep="last")]
    gap = v.index.to_series().diff() / pd.Timedelta("1h")
    v = v.assign(oi_prev=v["oi_usd"].shift(1), ok=(gap <= MAX_GAP_H) & (gap > 0))
    v["d_oi"] = np.where(v["ok"], v["oi_usd"] - v["oi_prev"], np.nan)
    return v.reindex(index)[["oi_prev", "d_oi", "buy_ratio"]]


def clusters(grid: Grid, notional: np.ndarray, price: float, side: str, n: int = 3,
             span: float = SPAN[0]) -> list[dict]:
    p = grid.prices
    m = (p < price) & (p >= price * (1 - span)) if side == "long" else (p > price) & (p <= price * (1 + span))
    x = np.where(m, notional, 0.0)
    w = max(1, int(round(math.log1p(WIN) / STEP)))
    sm = np.convolve(x, np.ones(2 * w + 1), mode="same")
    raw: list[list[int]] = []  # [a, b) bin windows; adjacent windows (gap <= 0.3%) merge into one cluster
    x0 = x.copy()
    own = np.full(len(x), -1)  # each bin belongs to at most one cluster (no double counting)
    for _ in range(4 * n):
        if len(raw) >= n:
            break
        j = int(np.argmax(sm))
        if sm[j] <= 0:
            break
        j0 = max(0, j - w)
        j = j0 + int(np.argmax(x[j0:j + w + 1]))  # smoothed plateaus: re-center on the biggest bin
        a, b = max(0, j - w), min(len(x), j + w + 1)
        x[a:b] = 0  # claimed
        sm = np.convolve(x, np.ones(2 * w + 1), mode="same")
        hit = next((r for r in raw if a <= r[1] + 3 and b >= r[0] - 3
                    and max(r[1], b) - min(r[0], a) <= MAX_W_BINS), None)
        if hit:
            hit[0], hit[1] = min(hit[0], a), max(hit[1], b)
            cid = raw.index(hit)
        else:
            raw.append([a, b])
            cid = len(raw) - 1
        own[a:b] = np.where(own[a:b] == -1, cid, own[a:b])
    out = []
    for cid, (a, b) in enumerate(raw[:n]):
        seg = np.where(own[a:b] == cid, x0[a:b], 0.0)
        usd = float(seg.sum())
        if usd <= 0:
            continue
        nz = np.nonzero(seg > seg.max() * 0.02)[0]
        lo, hi = p[a + nz[0]], p[a + nz[-1]]
        mid = float((p[a:b] * seg).sum() / usd)  # notional-weighted center
        out.append(dict(side=side, low=round(float(lo), 1), high=round(float(hi), 1), peak=round(mid, 1),
                        usd=round(usd), usd_ko=usd_ko(usd), dist_pct=round((mid / price - 1) * 100, 1)))
    out.sort(key=lambda c: -c["usd"])
    return out


def run(bars: pd.DataFrame, venues: dict[str, pd.DataFrame], gate_liq: pd.DataFrame | None = None,
        days: int = DAYS, validate: bool = True) -> dict:
    """bars: hourly OHLC (UTC index, bar open). venues: {name: df(oi_usd, buy_ratio)}."""
    bars = bars[bars.index >= bars.index[-1] - pd.Timedelta(days=days)]
    idx = bars.index
    grid = Grid(float(bars["low"].min()) * 0.3, float(bars["high"].max()) * 2.2)
    lev = np.array(list(LEV)), np.array(list(LEV.values()))
    deltas = {}
    for v, df in venues.items():
        if df is not None and len(df):
            dd = _venue_deltas(df, idx)
            deltas[v] = tuple(dd[c].values.astype(float) for c in ("oi_prev", "d_oi", "buy_ratio"))
    L = {v: np.zeros(grid.n) for v in deltas}
    S = {v: np.zeros(grid.n) for v in deltas}
    decay = 0.5 ** (1 / (24 * HALF_LIFE_D))
    H, Lo, C, O = (bars[c].values.astype(float) for c in ("high", "low", "close", "open"))
    tp = (H + Lo + C) / 3
    removed_long = np.zeros(len(idx))
    removed_short = np.zeros(len(idx))
    used = {v: 0 for v in deltas}
    last_t = {v: None for v in deltas}
    # validation bookkeeping
    warm = idx[0] + pd.Timedelta(days=WARMUP_D)
    touch_long = np.zeros(len(idx), bool)
    touch_short = np.zeros(len(idx), bool)
    exc_long = np.zeros(len(idx))
    exc_short = np.zeros(len(idx))
    for i in range(len(idx)):
        if validate and i > 0 and idx[i] >= warm:
            tl = sum(L.values())
            ts = sum(S.values())
            prev = C[i - 1]
            cl = clusters(grid, tl, prev, "long")
            cs = clusters(grid, ts, prev, "short")
            touch_long[i] = any(Lo[i] <= c["high"] for c in cl)
            touch_short[i] = any(H[i] >= c["low"] for c in cs)
            exc_long[i] = max(0.0, 1 - Lo[i] / prev)
            exc_short[i] = max(0.0, H[i] / prev - 1)
        kl = int(grid.idx(np.array([Lo[i]]))[0])
        kh = int(grid.idx(np.array([H[i]]))[0])
        for v in deltas:
            L[v] *= decay
            S[v] *= decay
            removed_long[i] += L[v][kl:].sum()
            L[v][kl:] = 0
            removed_short[i] += S[v][:kh + 1].sum()
            S[v][:kh + 1] = 0
            oi_prev, dv, s = deltas[v][0][i], deltas[v][1][i], deltas[v][2][i]
            if not np.isfinite(dv):
                continue
            used[v] += 1
            last_t[v] = idx[i]
            if dv < 0 and oi_prev > 0:
                f = max(0.0, 1 + dv / oi_prev)
                L[v] *= f
                S[v] *= f
                continue
            if not np.isfinite(s):
                s = 0.55 if C[i] >= O[i] else 0.45
            s = min(max(s, CLAMP[0]), CLAMP[1])
            P = tp[i]
            ll = grid.idx(P * (1 - 1 / lev[0] + MMR))
            ss = grid.idx(P * (1 + 1 / lev[0] - MMR))
            np.add.at(L[v], ll, dv * s * lev[1])
            np.add.at(S[v], ss, dv * (1 - s) * lev[1])
    tot_l = sum(L.values()) if L else np.zeros(grid.n)
    tot_s = sum(S.values()) if S else np.zeros(grid.n)
    res = dict(grid=grid, long=tot_l, short=tot_s, per_venue={v: (L[v], S[v]) for v in L},
               used_bars=used, last_t={v: (str(t) if t is not None else None) for v, t in last_t.items()},
               removed_long=removed_long, removed_short=removed_short, index=idx, price=float(C[-1]))
    if validate and gate_liq is not None and len(gate_liq):
        res["validation"] = validation(idx, gate_liq, touch_long, touch_short, exc_long, exc_short,
                                       removed_long, removed_short, warm)
    return res


def _spikes(series: pd.Series, idx) -> tuple[np.ndarray, np.ndarray]:
    s = series.reindex(idx)
    have = s.notna().values
    thr = float(s.dropna().quantile(SPIKE_Q)) if s.notna().sum() > 48 else np.inf
    sp = (s.fillna(0).values >= thr) & have & (thr > 0)
    nxt = np.r_[sp[1:], False]  # bucket timing unknown -> same hour or next hour
    return sp | nxt, have


def validation(idx, gate_liq, tl, ts, el, es, rl, rs, warm) -> dict:
    """How often a touch of a predicted top-3 cluster came with an actual Gate.io liquidation spike
    (same side, top 10% hour, same or next hour), vs (a) all hours and (b) hours with an equally
    large move toward that side that touched no top cluster."""
    win = np.asarray(idx >= warm)
    out = {}
    tot_n = tot_h = 0
    for side, touch, exc, col in (("long", tl, el, "long_liq_usd"), ("short", ts, es, "short_liq_usd")):
        sp, have = _spikes(gate_liq[col], idx)
        ok = win & have
        t = touch & ok
        n, h = int(t.sum()), int((sp & t).sum())
        base = float(sp[ok].mean()) if ok.any() else None
        med = float(np.median(exc[t])) if n else 0.0
        ctrl = ok & ~touch & (exc >= med) & (exc > 0)
        ctrl_rate = float(sp[ctrl].mean()) if ctrl.any() else None
        out[side] = dict(n_touch=n, n_hit=h, hit_rate=round(100 * h / n, 1) if n else None,
                         base_rate=round(100 * base, 1) if base is not None else None,
                         ctrl_rate=round(100 * ctrl_rate, 1) if ctrl_rate is not None else None,
                         n_ctrl=int(ctrl.sum()))
        tot_n += n
        tot_h += h
    # model-removed vs actual (rank correlation over hours with data)
    act = (gate_liq["long_liq_usd"] + gate_liq["short_liq_usd"]).reindex(idx)
    mdl = pd.Series(rl + rs, index=idx)
    m = act.notna() & pd.Series(win, index=idx)
    corr = float(mdl[m].rank().corr(act[m].rank())) if m.sum() > 48 else None
    hours = int(m.sum())
    out.update(n_touch=tot_n, n_hit=tot_h, hit_rate=round(100 * tot_h / tot_n, 1) if tot_n else None,
               hours=hours, spike_rule=f"Gate.io 같은 방향 청산액이 기간 상위 {round((1 - SPIKE_Q) * 100)}%인 시간(같은 시간 또는 다음 시간)",
               rank_corr=round(corr, 2) if corr is not None and np.isfinite(corr) else None,
               from_utc=str(warm)[:16])
    return out


def bins_payload(res: dict, span: float = SPAN[1]) -> list[list]:
    g, price = res["grid"], res["price"]
    m = (g.prices >= price * (1 - span)) & (g.prices <= price * (1 + span))
    rows = []
    for p, lv, sv in zip(g.prices[m], res["long"][m], res["short"][m]):
        if lv >= 1 or sv >= 1:
            rows.append([round(float(p), 1), int(round(lv)), int(round(sv))])
    return rows


def imbalance(res: dict, price: float) -> list[dict]:
    g = res["grid"].prices
    out = []
    for sp in SPAN:
        above = float(res["short"][(g > price) & (g <= price * (1 + sp))].sum())
        below = float(res["long"][(g < price) & (g >= price * (1 - sp))].sum())
        out.append(dict(span_pct=round(sp * 100), above=round(above), below=round(below),
                        above_ko=usd_ko(above), below_ko=usd_ko(below),
                        ratio=round(above / below, 2) if below > 0 else None))
    return out


def mark_zones(zones: dict | None, top: list[dict], pad: float = 0.0025):
    """Attach liq={side, low, high, usd_ko} to 목표 구간 entries overlapping a top cluster."""
    if not zones:
        return
    for key in ("zones", "more", "near"):
        for z in zones.get(key) or []:
            lo, hi = z["low"] * (1 - pad), z["high"] * (1 + pad)
            hit = [c for c in top if c["low"] <= hi and c["high"] >= lo]
            if hit:
                c = max(hit, key=lambda c: c["usd"])
                z["liq"] = dict(side=c["side"], low=c["low"], high=c["high"], usd=c["usd"], usd_ko=c["usd_ko"])
            else:
                z.pop("liq", None)
