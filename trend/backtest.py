"""Bar-loop simulator + metrics + random control + multiple-testing + leverage/ruin.

Conventions
- decision at close of bar t -> fill at open of bar t+1.
- position held as fixed coin qty sized at entry: qty = dir*size*lev*equity/open.
- costs = (fee+slip) * |traded notional|.
- funding (perp only): at each funding time T inside a bar [start,end), cash -= qty*open*rate
  (long pays a positive rate, short receives it). Charged to the position held after that bar's open fill.
- intrabar ATR stop (event mode): exit at stop price, or at open if gapped through.
- liquidation (isolated, all equity as margin, maint 0.4%): if equity at the bar's worst price
  <= 0.004 * notional -> equity set to 0 and the run stops (ruin).
"""
import numpy as np
import pandas as pd
from scipy import stats

from . import strategies as S
from .data import WINDOWS

MM = 0.004
BASE_COST = 0.0005 + 0.0002


def _window(idx, period, drop_last_partial):
    a, b = WINDOWS[period]
    m = idx >= pd.Timestamp(a, tz="UTC")
    if b:
        m &= idx < pd.Timestamp(b, tz="UTC") + pd.Timedelta(days=1)
    w = np.where(m)[0]
    if drop_last_partial:
        w = w[:-1]
    return w[0], w[-1]


def simulate(v, data, period, cost=BASE_COST, lev=1.0, vt=None, sig=None):
    """v: variant dict (base rule). vt: None or dict(target_vol, cap, days) for vol-target overlay."""
    sig = sig or S.signal(v, data)
    df = data[sig["tf"]]
    O, H, L, C = (df[k].values for k in ["open", "high", "low", "close"])
    idx = df.index
    n = len(df)
    i0, i1 = _window(idx, period, drop_last_partial=(period == "CONTAM"))
    bar = pd.Timedelta(hours=4) if sig["tf"] == "h4" else pd.Timedelta(days=1)

    # funding per bar (sum of rates whose timestamp falls in [start, start+bar))
    fund = np.zeros(n)
    if data.get("funding") is not None:
        f = data["funding"]
        pos = np.searchsorted(idx.values, f.index.values, side="right") - 1
        ok = (pos >= 0) & (f.index.values < (idx[np.clip(pos, 0, n - 1)] + bar).values)
        np.add.at(fund, pos[ok], f.values[ok])

    if sig["mode"] == "state":
        tgt = sig["target"].values
    else:
        ent, exl, exs, sd = (sig[k].values for k in ["entry", "exit_long", "exit_short", "stop_dist"])
    if vt:
        sz = S.vol_target_size(df, sig["tf"], vt["target_vol"], vt["cap"], vt["days"]).values
        if sig["tf"] == "h4":
            daily_close = (idx.hour == 20)
        else:
            daily_close = np.ones(n, bool)

    bal = 1.0      # equity after last mark (cash-like, realized at ep)
    qty = 0.0
    ep = np.nan    # mark reference price
    stop = np.nan
    cur_dir, cur_size = 0, 0.0
    eq = np.full(n, np.nan)
    trades = []
    tr = None  # open trade record
    liquidated = False

    def equity(p):
        return bal + (qty * (p - ep) if qty != 0 else 0.0)

    def trade_to(new_qty, price, t, reason):
        nonlocal bal, qty, ep, tr
        e_before = equity(price)
        dq = new_qty - qty
        c = abs(dq) * price * cost
        bal = e_before - c
        old = qty
        qty = new_qty
        ep = price
        # trade bookkeeping (same-sign segment = one trade)
        if old != 0 and (new_qty == 0 or np.sign(new_qty) != np.sign(old)):
            # close cost belongs to the closing trade; for reversal split cost
            c_close = abs(old) * price * cost
            tr["exit_t"] = idx[t]; tr["exit_i"] = t; tr["exit_px"] = price; tr["reason"] = reason
            tr["e_close"] = e_before - c_close
            tr["ret"] = tr["e_close"] / tr["e_open"] - 1
            trades.append(tr); tr = None
            if new_qty != 0:
                bal_after_close = e_before - c_close
                tr = dict(dir=int(np.sign(new_qty)), entry_t=idx[t], entry_i=t, entry_px=price,
                          e_open=bal_after_close, mae=0.0, entry_lev=abs(new_qty) * price / bal_after_close)
        elif old == 0 and new_qty != 0:
            tr = dict(dir=int(np.sign(new_qty)), entry_t=idx[t], entry_i=t, entry_px=price, e_open=e_before, mae=0.0,
                      entry_lev=abs(new_qty) * price / e_before)
        elif old != 0 and new_qty != 0:  # same-direction resize (vol-target): track max leverage in trade
            tr["entry_lev"] = max(tr["entry_lev"], abs(new_qty) * price / bal)

    for t in range(i0, i1 + 1):
        o = O[t]
        # ---- 1) orders decided at close t-1, filled at open t
        if t > i0 or True:
            p = t - 1
            new_dir, new_size = cur_dir, cur_size
            if sig["mode"] == "state":
                d = tgt[p]
                if not np.isnan(d):
                    new_dir = int(d)
            else:
                if cur_dir > 0 and exl[p]:
                    new_dir = 0
                if cur_dir < 0 and exs[p]:
                    new_dir = 0
                if ent[p] != 0 and ent[p] != new_dir and not np.isnan(sd[p]):
                    new_dir = int(ent[p])
            if vt:
                s_now = sz[p]
                if np.isnan(s_now):
                    s_now = 1.0
                if new_dir != cur_dir:
                    new_size = s_now
                elif new_dir != 0 and daily_close[p] and cur_size > 0 and abs(s_now - cur_size) / cur_size > 0.20:
                    new_size = s_now
            else:
                new_size = 1.0
            if new_dir != cur_dir or (new_dir != 0 and new_size != cur_size):
                e_now = equity(o)
                nq = new_dir * new_size * lev * e_now / o if new_dir != 0 else 0.0
                trade_to(nq, o, t, "signal")
                if sig["mode"] == "event" and new_dir != 0 and new_dir != cur_dir:
                    stop = o - new_dir * sd[p]
                cur_dir, cur_size = new_dir, (new_size if new_dir != 0 else 0.0)
        # ---- 2) funding during bar
        if qty != 0 and fund[t] != 0:
            bal -= qty * o * fund[t]
        # ---- 3) MAE, liquidation, stop
        if qty != 0:
            worst = L[t] if qty > 0 else H[t]
            tr["mae"] = max(tr["mae"], (tr["entry_px"] - worst) / tr["entry_px"] * np.sign(qty))
            if equity(worst) <= MM * abs(qty) * worst:
                bal, qty = 0.0, 0.0
                tr.update(exit_t=idx[t], exit_i=t, exit_px=worst, reason="LIQ", e_close=0.0, ret=-1.0)
                trades.append(tr); tr = None
                liquidated = True
                eq[t:i1 + 1] = 0.0
                break
            if sig["mode"] == "event" and not np.isnan(stop):
                hit = (qty > 0 and L[t] <= stop) or (qty < 0 and H[t] >= stop)
                if hit:
                    px = min(o, stop) if qty > 0 else max(o, stop)
                    trade_to(0.0, px, t, "stop")
                    cur_dir, cur_size, stop = 0, 0.0, np.nan
        # ---- 4) mark at close
        eq[t] = equity(C[t])
    if not liquidated and qty != 0:
        trade_to(0.0, C[i1], i1, "end")
        eq[i1] = bal
    eqs = pd.Series(eq[i0:i1 + 1], index=idx[i0:i1 + 1])
    tdf = pd.DataFrame(trades)
    if len(tdf):
        tdf["bars"] = tdf["exit_i"] - tdf["entry_i"]
    return dict(equity=eqs, trades=tdf, liquidated=liquidated, tf=sig["tf"], i0=i0, i1=i1, df=df, fund=fund)


def buy_hold(data, period, cost=BASE_COST):
    df = data["d1"]
    i0, i1 = _window(df.index, period, drop_last_partial=(period == "CONTAM"))
    px = df["close"].values[i0:i1 + 1]
    e = (1 - cost) * px / df["open"].values[i0]
    e[-1] *= (1 - cost)
    return pd.Series(e, index=df.index[i0:i1 + 1])


# ------------------------------------------------------------------ metrics
def daily(eq):
    return eq.resample("1D").last().dropna()


def metrics(res_or_eq, trades=None):
    if isinstance(res_or_eq, dict):
        eq, trades = res_or_eq["equity"], res_or_eq["trades"]
    else:
        eq = res_or_eq
    d = daily(eq)
    yrs = (eq.index[-1] - eq.index[0]).total_seconds() / (365.25 * 86400)
    tot = eq.iloc[-1] / 1.0 - 1
    cagr = (eq.iloc[-1]) ** (1 / yrs) - 1 if eq.iloc[-1] > 0 else -1.0
    dd = (eq / eq.cummax() - 1).min()
    r = np.log(d.clip(lower=1e-12)).diff().dropna()
    sharpe = r.mean() / r.std() * np.sqrt(365) if r.std() > 0 else 0.0
    out = dict(years=round(yrs, 2), total_ret=tot, cagr=cagr, max_dd=-dd, calmar=(cagr / -dd if dd < 0 else np.nan),
               sharpe=sharpe)
    if trades is not None and len(trades):
        rr = trades["ret"]
        w, l = rr[rr > 0].sum(), -rr[rr < 0].sum()
        out.update(trades=len(rr), win_rate=(rr > 0).mean(), expectancy=rr.mean(), pf=(w / l if l > 0 else np.inf),
                   avg_bars=trades["bars"].mean(), long_share=(trades["dir"] > 0).mean(),
                   stops=int((trades["reason"] == "stop").sum()))
    elif trades is not None:
        out.update(trades=0, win_rate=np.nan, expectancy=np.nan, pf=np.nan, avg_bars=np.nan, long_share=np.nan, stops=0)
    return out


# ------------------------------------------------------------------ random-entry control
def random_control(res, cost=BASE_COST, n_runs=1000, seed=42):
    """Shuffle trade lengths, directions and flat-gap lengths (keeps count, holding distribution,
    direction mix, exposure). Each random trade: open->open, same costs + funding. Statistic = sum of
    log(1+trade net return). Actual statistic uses the strategy's real net trade returns."""
    tdf = res["trades"]
    df, i0, i1, fund = res["df"], res["i0"], res["i1"], res["fund"]
    O = df["open"].values
    C = df["close"].values
    cf = np.concatenate([[0.0], np.cumsum(fund * O)])  # notional-weighted funding (fixed coin qty)
    lens = tdf["bars"].values.astype(int)
    lens = np.maximum(lens, 1)
    dirs = tdf["dir"].values
    sizes = tdf["entry_lev"].values if "entry_lev" in tdf else np.ones(len(tdf))
    starts = tdf["entry_i"].values
    ends = starts + lens
    gaps = np.concatenate([[starts[0] - i0], starts[1:] - ends[:-1], [i1 + 1 - ends[-1]]])
    gaps = np.maximum(gaps, 0)
    actual = np.log1p(tdf["ret"].clip(lower=-0.999)).sum()
    rng = np.random.default_rng(seed)
    out = np.empty(n_runs)
    for k in range(n_runs):
        L_ = rng.permutation(lens); D_ = rng.permutation(dirs); G_ = rng.permutation(gaps); Z_ = rng.permutation(sizes)
        s = i0 + np.cumsum(G_[:len(L_)]) + np.concatenate([[0], np.cumsum(L_)[:-1]])
        e = s + L_
        e = np.minimum(e, i1 + 1)
        ok = s <= i1
        s, e, D, Z = s[ok], e[ok], D_[ok], Z_[ok]
        px_in = O[s]
        px_out = np.where(e <= i1, O[np.minimum(e, len(O) - 1)], C[i1])
        g = px_out / px_in
        fsum = (cf[e] - cf[s]) / px_in
        r = Z * (D * (g - 1) - cost * (1 + g) - D * fsum)
        out[k] = np.log1p(np.clip(r, -0.999, None)).sum()
    pct = (out < actual).mean() * 100
    return dict(actual=actual, pctile=pct, p_value=(out >= actual).mean(), rand_median=np.median(out),
                rand_p95=np.percentile(out, 95), n_runs=n_runs)


# ------------------------------------------------------------------ multiple testing
def deflated_sharpe(sr_sel_daily, sr_trials_daily, T, skew, kurt):
    """Bailey & Lopez de Prado 2014. SRs in per-day units. kurt = non-excess."""
    N = len(sr_trials_daily)
    g = 0.5772156649
    v = np.var(sr_trials_daily, ddof=1)
    sr0 = np.sqrt(v) * ((1 - g) * stats.norm.ppf(1 - 1 / N) + g * stats.norm.ppf(1 - 1 / (N * np.e)))
    z = (sr_sel_daily - sr0) * np.sqrt(T - 1) / np.sqrt(1 - skew * sr_sel_daily + (kurt - 1) / 4 * sr_sel_daily ** 2)
    return dict(dsr=stats.norm.cdf(z), sr0_ann=sr0 * np.sqrt(365), N=N)


def psr(r):
    sr = r.mean() / r.std()
    T = len(r)
    z = sr * np.sqrt(T - 1) / np.sqrt(1 - stats.skew(r) * sr + (stats.kurtosis(r, fisher=False) - 1) / 4 * sr ** 2)
    return stats.norm.cdf(z)


def white_rc(R, n_boot=2000, block=10, seed=7):
    """R: T x K daily returns. H0: best mean <= 0. Stationary bootstrap."""
    R = np.asarray(R)
    T, K = R.shape
    m = R.mean(0)
    V = np.sqrt(T) * m.max()
    rng = np.random.default_rng(seed)
    p = 1.0 / block
    Vb = np.empty(n_boot)
    for b in range(n_boot):
        idx = np.empty(T, int)
        idx[0] = rng.integers(T)
        u = rng.random(T)
        jumps = rng.integers(T, size=T)
        for t in range(1, T):
            idx[t] = jumps[t] if u[t] < p else (idx[t - 1] + 1) % T
        Vb[b] = np.sqrt(T) * (R[idx].mean(0) - m).max()
    return dict(stat=V, p_value=(Vb >= V).mean(), best=int(m.argmax()))


# ------------------------------------------------------------------ ruin bootstrap
def ruin_bootstrap(trades, levs=(1, 2, 3, 5), n=2000, seed=11, dd_ruin=0.5):
    rng = np.random.default_rng(seed)
    r = trades["ret"].values
    mae = trades["mae"].values
    el = trades["entry_lev"].values if "entry_lev" in trades else np.ones(len(r))
    N = len(r)
    out = {}
    for L_ in levs:
        liq = 0; ddr = 0; finals = []
        for _ in range(n):
            k = rng.integers(N, size=N)
            rl = np.where(mae[k] >= 1.0 / (L_ * el[k]) - MM, -1.0, L_ * r[k])
            eq = np.cumprod(1 + np.clip(rl, -1, None))
            if (rl <= -1).any():
                liq += 1
            if (eq / np.maximum.accumulate(np.r_[1.0, eq])[1:] - 1).min() <= -dd_ruin or eq[-1] <= 0:
                ddr += 1
            finals.append(eq[-1])
        out[L_] = dict(p_liquidation=liq / n, p_dd50_or_ruin=ddr / n, median_final=float(np.median(finals)))
    return out
