"""Example charts: counts as known at historic moments + the current chart and signal."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from wave.chart import draw_counts, set_korean_font  # noqa: E402
from wave.counter import top_counts  # noqa: E402
from wave.pipeline import REPORT, context, get_snaps  # noqa: E402
from wave.precompute import mults  # noqa: E402
from wave.signal import current_signal  # noqa: E402
from wave.zigzag import multi_zigzag  # noqa: E402

MOMENTS = [("2021-11-20", "2021 고점 직후 (2021-11-10 고점 69k)", "ex_2021_top.png"),
           ("2022-11-28", "2022 바닥 직후 (2022-11-21 저점 15.5k)", "ex_2022_bottom.png"),
           ("2024-03-20", "2024 상승장 중간 (2024-03-14 고점 73k)", "ex_2024_run.png"),
           ("2025-10-15", "2025 사상 최고가 직후 (2025-10-06 고점 126k)", "ex_2025_top.png")]


def main():
    set_korean_font()
    P = json.loads((REPORT / "frozen_params.json").read_text())
    h1, h4, d1, fund, asof, m = context()
    s4, dtr, sd = get_snaps(h4, d1, P["base"], P["N"])
    for date, title, fn in MOMENTS:
        k = int(h4.index.searchsorted(pd.Timestamp(date, tz="UTC"))) - 1
        fig, ax = plt.subplots(figsize=(12, 6))
        draw_counts(ax, h4, k, s4[k], before=420, after=150,
                    title=f"4h 카운트 (당시 {h4.index[k] + pd.Timedelta('4h'):%Y-%m-%d %H:%M} UTC 기준 상위 3개) - {title}")
        fig.tight_layout(); fig.savefig(REPORT / fn, dpi=110); plt.close(fig)
    # current
    sig = current_signal(update=False, asof=str(asof))
    zz4 = multi_zigzag(h4, mults(P["base"]))
    top, _ = top_counts(zz4, len(h4) - 1, N=P["N"], K=5)
    zzd = multi_zigzag(d1, mults(P["base"]))
    topd, _ = top_counts(zzd, len(d1) - 1, N=P["N"], K=5)
    fig, axes = plt.subplots(2, 1, figsize=(12, 11))
    draw_counts(axes[0], d1, len(d1) - 1, topd, before=700, title="일봉(Bitstamp 현물) 상위 3개 카운트 - 상위 등급 맥락")
    draw_counts(axes[1], h4, len(h4) - 1, top, before=300, ncount=3,
                title=f"4h(바이낸스 무기한) 상위 3개 카운트 - {sig['asof_utc'][:16]} UTC")
    s = sig
    if s["setup"]:
        ax = axes[1]
        for name, v, col in (("진입", s["entry"], "black"), ("손절", s["stop"], "red"), ("TP1", s["tp1"], "green"),
                             ("TP2", s["tp2"], "darkgreen")):
            if v:
                ax.axhline(v, color=col, lw=1.2)
                ax.annotate(f"{s['setup']} {name} {v:,.0f}", (h4.index[-1], v), color=col, fontsize=8, ha="right",
                            xytext=(-4, 3), textcoords="offset points")
    fig.tight_layout(); fig.savefig(REPORT / "current_chart.png", dpi=110); plt.close(fig)
    (REPORT / "current_signal.json").write_text(json.dumps(sig, indent=1, ensure_ascii=False))
    print("charts done")


if __name__ == "__main__":
    main()
