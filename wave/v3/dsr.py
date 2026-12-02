"""Deflated Sharpe Ratio (Bailey & Lopez de Prado, 2014)."""
from __future__ import annotations

import math

import numpy as np
from scipy.stats import norm

EULER = 0.5772156649


def expected_max_sr(var_sr: float, n_trials: int) -> float:
    if n_trials <= 1 or var_sr <= 0:
        return 0.0
    return math.sqrt(var_sr) * ((1 - EULER) * norm.ppf(1 - 1 / n_trials) + EULER * norm.ppf(1 - 1 / (n_trials * math.e)))


def dsr(returns, var_sr: float, n_trials: int):
    r = np.asarray(returns, float)
    T = len(r)
    if T < 3 or r.std(ddof=1) == 0:
        return dict(sr=float("nan"), sr0=float("nan"), dsr=float("nan"), T=T)
    sr = r.mean() / r.std(ddof=1)
    z = (r - r.mean()) / r.std(ddof=0)
    g3, g4 = float((z ** 3).mean()), float((z ** 4).mean())
    sr0 = expected_max_sr(var_sr, n_trials)
    den = math.sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2))
    p = float(norm.cdf((sr - sr0) * math.sqrt(T - 1) / den))
    return dict(sr=float(sr), sr0=float(sr0), dsr=p, p_value=1 - p, T=T, skew=g3, kurt=g4, n_trials=n_trials,
                var_sr=float(var_sr))
