"""PNG equity curves per period (selected, base, all variants faint) vs buy & hold. Reads results/*.pkl only."""
import os, pickle
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(HERE, "results")
TITLE = {"TRAIN": "TRAIN 2020-04..2022-12 (Binance perp)",
         "HOLDOUT": "HOLDOUT 2014-01..2019-08 (Bitstamp spot, run once)",
         "CONTAM": "ALREADY-SEEN 2023-01..2026-12 (Binance perp, contaminated)"}


def main():
    for P in ["TRAIN", "HOLDOUT", "CONTAM"]:
        d = pickle.load(open(os.path.join(R, f"{P}.pkl"), "rb"))
        eqs, bh, out = d["eqs"], d["bh"], d["out"]
        sel = out["final_selected"]; base = out["selection"]["base_best"]
        fig, ax = plt.subplots(figsize=(10, 5.2), dpi=120)
        for k, e in eqs.items():
            if k.startswith("V") and "_lev" not in k and k not in (sel, base):
                ax.plot(e.index, e.values, color="#b8b8b8", lw=0.7, alpha=0.7)
        ax.plot([], [], color="#b8b8b8", lw=0.7, label="other 9 variants")
        ax.plot(bh.index, bh.values, color="#444444", lw=1.4, label="Buy & hold BTC")
        ax.plot(eqs[base].index, eqs[base].values, color="#e08a00", lw=1.2, label=f"base {base}")
        ax.plot(eqs[sel].index, eqs[sel].values, color="#1f5fbf", lw=2.0, label=f"SELECTED {sel} (vol-target on base)")
        ax.set_yscale("log"); ax.set_ylabel("equity (start = 1, log scale, 1x)")
        ax.set_title(TITLE[P]); ax.grid(alpha=0.3, which="both"); ax.legend(fontsize=8, loc="upper left")
        fig.tight_layout(); fig.savefig(os.path.join(HERE, f"equity_{P}.png")); plt.close(fig)
        # yearly table
        y = {}
        for k in [sel, base, "V01_ema4h_20_50_LS"]:
            e = eqs[k].resample("YE").last(); y[k] = e.pct_change().fillna(e.iloc[0] - 1)
        b = bh.resample("YE").last(); y["buy_hold"] = b.pct_change().fillna(b.iloc[0] - 1)
        t = pd.DataFrame(y); t.index = t.index.year
        t.to_csv(os.path.join(R, f"{P}_yearly.csv"))
        print(P); print((t * 100).round(1))


if __name__ == "__main__":
    main()
