"""Live view of the frozen engine (v1 or v2) on freshly fetched bars: counts at any closed
4h bar, the higher-degree daily trend, and the armed setups usable at a closed 1h bar.
Same functions and timing rules as the backtest (wave/backtest.py)."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from wave.backtest import build_market
from wave.counter import top_counts
from wave.counter_v2 import counter_for
from wave.precompute import mults
from wave.setups import setups_from_counts
from wave.zigzag import multi_zigzag

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report"


def load_params(engine="v2"):
    f = REPORT / ("v2_frozen_params.json" if engine == "v2" else "frozen_params.json")
    P = json.loads(f.read_text())
    P.setdefault("engine", engine)
    return P


def load_verdicts(engine="v2"):
    """Holdout gate verdict per book; {} if the holdout has not been run."""
    f = REPORT / "v2_results.json"
    if not f.exists():
        return {}
    R = json.loads(f.read_text())
    return R.get(f"verdict_HOLDOUT_{engine}", {})


def load_caveats(engine="v2"):
    """Books that passed the holdout but failed elsewhere (TRAIN / contaminated 2023+)."""
    f = REPORT / "v2_results.json"
    if not f.exists() or engine != "v2":
        return {}
    R = json.loads(f.read_text())
    out = {}
    for book, v in R.get("verdict_HOLDOUT_v2", {}).items():
        if v != "PASS":
            continue
        bad = [lab for lab, key in (("TRAIN 2019-22", "TRAIN"), ("2023+ (이미 본 구간)", "CONTAMINATED_2023plus"))
               if R.get(key, {}).get("v2", {}).get(book, {}).get("verdict") != "PASS"]
        if bad:
            out[book] = "다른 구간 불합격: " + ", ".join(bad)
    return out


class _Counts:
    def __init__(self, df, P, engine):
        self.P, self.engine = P, engine
        if engine == "v2":
            self.cv = counter_for(df, P["base"])
        else:
            self.zz = multi_zigzag(df, mults(P["base"]))
        self.memo = {}

    def at(self, t):
        if t not in self.memo:
            if t < 1:
                self.memo[t] = []
            elif self.engine == "v2":
                self.memo[t] = self.cv.top_counts(t, N=self.P["N"], K=self.P.get("K", 5))[0]
            else:
                self.memo[t] = top_counts(self.zz, t, N=self.P["N"], K=self.P.get("K", 5))[0]
        return self.memo[t]


class LiveEngine:
    def __init__(self, h1, h4, d1, P, engine="v2"):
        """h1/h4/d1: CLOSED bars only."""
        self.P, self.engine = P, engine
        self.h1, self.h4, self.d1 = h1, h4, d1
        fund = pd.DataFrame({"rate": pd.Series(dtype=float)}, index=pd.DatetimeIndex([], tz="UTC"))
        self.m = build_market(h1, h4, d1, fund)
        self.c4 = _Counts(h4, P, engine)
        self.cd = _Counts(d1, P, engine)
        self.cfg = dict(max_stop=P["max_stop"], X=P["X"])
        if P.get("corr_kinds"):
            self.cfg["corr_kinds"] = tuple(P["corr_kinds"])

    def dtrend(self, j):
        di = int(self.m.d_of[j])
        if di < 0:
            return 0
        c = self.cd.at(di)
        return c[0].next_dir if c else 0

    def counts_at(self, j):
        k4 = int(self.m.k4_of[j])
        return k4, (self.c4.at(k4) if k4 >= 0 else [])

    def armed_at(self, j):
        k4, counts = self.counts_at(j)
        if not counts:
            return []
        return setups_from_counts(counts, k4, self.dtrend(j), self.cfg)

    def top_summary(self, j):
        k4, counts = self.counts_at(j)
        if not counts:
            return None
        c = counts[0]
        d = c.to_dict(self.h4.index)
        key = f"{c.kind}|{c.sub}|{'live' if c.live else 'done'}|" + ",".join(
            str(self.h4.index[b])[:13] for b in (c.idx[:-1] if c.live else c.idx))
        return dict(key=key, pattern=c.sub, complete=not c.live, score=round(c.score, 1),
                    next_dir="up" if c.next_dir > 0 else "down", invalidation=d["invalidation"],
                    points=d["points"], targets=d["targets"],
                    consensus_up=sum(1 for x in counts if x.next_dir > 0),
                    consensus_down=sum(1 for x in counts if x.next_dir < 0))


def fmt_count_line(top):
    if not top:
        return "카운트 없음"
    pts = " ".join(f"{p['label']} {p['price']:,.0f}" for p in top["points"])
    return (f"{top['pattern']}({'완성' if top['complete'] else '진행 중'}) · 다음 {'상승' if top['next_dir'] == 'up' else '하락'}"
            f" · 무효화 {top['invalidation']:,.0f} · {pts}")


def trig_ok(m, j, s):
    from wave.backtest import _trigger
    return bool(_trigger(m, j, s))


def finite(x):
    return x is not None and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))


__all__ = ["LiveEngine", "load_params", "load_verdicts", "fmt_count_line", "trig_ok", "np"]
