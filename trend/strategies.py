"""Signal generators. All signals are computed from data up to and including bar t's close
and are applied by the simulator at bar t+1's open (no look-ahead).

Each returns dict(mode, target | entry/exit arrays, stop_dist, tf).
- mode 'state': target[t] in {-1,0,1} (float) = desired position after next open.
- mode 'event': entry[t] in {-1,0,1}, exit_long[t], exit_short[t] bools, stop_dist[t] (price units, from fill).
"""
import json, os
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def load_list():
    return json.load(open(os.path.join(HERE, "strategy_list.json")))["variants"]


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def atr(df, n):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()  # simple-mean ATR


def signal(v, data):
    fam = v["family"]
    if fam == "ema_cross":
        df = data["h4"]
        f, s = ema(df["close"], v["fast"]), ema(df["close"], v["slow"])
        tgt = np.where(f > s, 1.0, -1.0 if v["mode"] == "long_short" else 0.0)
        tgt = pd.Series(tgt, index=df.index)
        tgt[s.isna() | (np.arange(len(df)) < v["slow"])] = np.nan  # warm-up
        return dict(tf="h4", mode="state", target=tgt)
    if fam == "sma_regime":
        df = data["d1"]
        m = df["close"].rolling(v["n"]).mean()
        tgt = pd.Series(np.where(df["close"] > m, 1.0, -1.0 if v["mode"] == "long_short" else 0.0), index=df.index)
        tgt[m.isna()] = np.nan
        return dict(tf="d1", mode="state", target=tgt)
    if fam == "tsmom":
        df = data["d1"]
        r = df["close"] / df["close"].shift(v["lookback"]) - 1
        tgt = pd.Series(np.sign(r).replace(0, 1.0), index=df.index)
        tgt[r.isna()] = np.nan
        sunday = df.index.dayofweek == 6  # Sunday bar closes Monday 00:00 UTC -> applied Monday open
        tgt[~sunday] = np.nan
        tgt = tgt.ffill()
        return dict(tf="d1", mode="state", target=tgt)
    if fam == "donchian":
        df = data["d1"]
        hiN = df["high"].rolling(v["entry"]).max().shift(1)
        loN = df["low"].rolling(v["entry"]).min().shift(1)
        hiX = df["high"].rolling(v["exit"]).max().shift(1)
        loX = df["low"].rolling(v["exit"]).min().shift(1)
        up = df["close"] > hiN
        dn = df["close"] < loN
        fresh_up = up & ~up.shift(1, fill_value=False)
        fresh_dn = dn & ~dn.shift(1, fill_value=False)
        entry = pd.Series(0.0, index=df.index)
        entry[fresh_up] = 1.0
        entry[fresh_dn] = -1.0
        ex_l = df["close"] < loX
        ex_s = df["close"] > hiX
        a = atr(df, v["atr_n"])
        valid = hiN.notna() & a.notna()
        entry[~valid] = 0.0
        return dict(tf="d1", mode="event", entry=entry, exit_long=ex_l.fillna(False),
                    exit_short=ex_s.fillna(False), stop_dist=v["atr_stop"] * a)
    raise ValueError(fam)


def vol_target_size(df, tf, target_vol=0.40, cap=2.0, days=30):
    """Size multiplier known at bar t close. Uses realized vol of the underlying on the bar grid."""
    lr = np.log(df["close"]).diff()
    bpd = 6 if tf == "h4" else 1
    vol = lr.rolling(days * bpd).std() * np.sqrt(365 * bpd)
    return (target_vol / vol).clip(upper=cap)
