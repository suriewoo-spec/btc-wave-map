"""Nested-count charts at three historic BTC moments + the current BTC chart, and
report/v3_current_signal.json."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from wave.v3 import bt3  # noqa: E402
from wave.v3.chart3 import plot_nested  # noqa: E402
from wave.v3.data import asof, btc_frames, btc_long_frames  # noqa: E402
from wave.v3.degrees import all_snapshots  # noqa: E402
from wave.v3.signal3 import current_signal_v3  # noqa: E402

REPORT = Path(__file__).resolve().parent.parent / "report"
MOMENTS = {"2017-12-17 12:00": "v3_nested_2017_top.png", "2020-03-13 12:00": "v3_nested_2020_crash.png",
           "2021-11-10 16:00": "v3_nested_2021_top.png"}


def main():
    fr = btc_long_frames()
    sn = all_snapshots(fr, 2.0, 13, pd.Timestamp("2014-01-01", tz="UTC"), "BTCUSDT")
    ctx = bt3.Ctx(fr, sn)
    out = {}
    for t, fn in MOMENTS.items():
        T = pd.Timestamp(t, tz="UTC")
        j = int(np.searchsorted(fr["h1"].index, T)) - 1   # 1h bar closing at T
        sc, _ = bt3.scenario_at(ctx, j, top=3)
        now = fr["h1"].index[j] + pd.Timedelta("1h")
        plot_nested(fr, sc[0], now, REPORT / fn, f"BTC nested counts as known at {now:%Y-%m-%d %H:%M} UTC "
                                                   f"(price {ctx.m.c[j]:,.0f})")
        out[t] = dict(price=float(ctx.m.c[j]), degrees=bt3.describe(sc[0]["chain"]), nest=sc[0]["nest"],
                      votes_up=bt3.votes(sc[0]["chain"], 1), votes_down=bt3.votes(sc[0]["chain"], -1))
    # current (frozen research data time)
    T = asof()
    frc = btc_frames(T)
    sig = current_signal_v3(update=False, asof=T, frames=frc)
    (REPORT / "v3_current_signal.json").write_text(json.dumps(sig, indent=1, ensure_ascii=False, default=str))
    snaps = {}
    from wave.counter_v2 import counter_for
    from wave.v3.nest import DEG_ORDER
    for g, k in (("1w", "w1"), ("1d", "d1"), ("4h", "h4"), ("1h", "h1")):
        df = frc[k]
        top = counter_for(df, 2.0).top_counts(len(df) - 1, N=13, K=5)[0]
        snaps[g] = [None] * (len(df) - 1) + [top]
    c2 = bt3.Ctx(frc, snaps)
    j = len(c2.m.c) - 1
    sc, _ = bt3.scenario_at(c2, j, top=3)
    plot_nested(frc, sc[0], frc["h1"].index[-1] + pd.Timedelta("1h"), REPORT / "v3_nested_current.png",
                f"BTC now ({frc['h1'].index[-1] + pd.Timedelta('1h'):%Y-%m-%d %H:%M} UTC, price {c2.m.c[j]:,.0f})")
    (REPORT / "v3_moments.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
