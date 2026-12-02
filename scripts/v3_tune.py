"""Engine v3: choose parameters on BTC TRAIN (2019-09-01 .. 2022-12-31) only, per the
pre-declared rule in report/v3_protocol.json. Writes report/v3_tuning_train.json and
report/v3_frozen_params.json (with hash)."""
import itertools
import json
import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import wave.backtest as B  # noqa: E402
from wave.v2 import param_hash  # noqa: E402
from wave.v3 import bt3  # noqa: E402
from wave.v3.data import asof  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report"
TRAIN_START, TRAIN_END = pd.Timestamp("2019-09-01", tz="UTC"), pd.Timestamp("2023-01-01", tz="UTC")
BASE, N = 2.0, 13


sys.path.insert(0, str(Path(__file__).resolve().parent))
from v3_walkforward import ctx_and_events  # noqa: E402  (same BTC long context + event cache)


def main():
    proto = json.loads((REPORT / "v3_protocol.json").read_text())
    G = proto["grid"]
    fr, ctx, ev, _, _ = ctx_and_events()
    h1 = fr["h1"]
    j0, j1 = int(np.searchsorted(h1.index, TRAIN_START)), int(np.searchsorted(h1.index, TRAIN_END))
    print("events", len(ev), flush=True)
    rows = []
    for rule, ms, trig, be, vp in itertools.product(G["rule"], G["max_stop"], G["trig"], G["be"], G["vp"]):
        P = dict(rule=rule, max_stop=ms, trig=trig, be=be, vp=vp)
        tr = [t for t in bt3.run3(ctx, ev, j0, j1, P)]
        mt = B.metrics(ctx.m, tr, j0, j1)
        rows.append(dict(P, trades=mt["trades"], pf=mt["pf"], exp=mt["exp_pct"], maxdd=mt["maxdd"],
                         win=mt["win_rate"], cagr=mt["cagr"]))
    df = pd.DataFrame(rows)
    pick = None
    for mn in (60, 40):
        ok = df[df.trades >= mn]
        if len(ok):
            pick = ok.sort_values(["pf", "exp"], ascending=False).iloc[0]
            break
    (REPORT / "v3_tuning_train.json").write_text(json.dumps(dict(rows=rows, min_trades_used=mn), indent=1,
                                                             default=float))
    print(df.sort_values("pf", ascending=False).head(25).to_string(), flush=True)
    if "--freeze" in sys.argv:
        P = dict(engine="v3", base=BASE, N=N, K=5, rule=pick["rule"], max_stop=float(pick["max_stop"]),
                 trig=pick["trig"], be=bool(pick["be"]), vp=bool(pick["vp"]),
                 selected_on="TRAIN 2019-09-01..2022-12-31 BTCUSDT only", data_asof=str(asof()),
                 protocol_hash=proto["sha256_16"], frozen_utc=datetime.now(timezone.utc).isoformat())
        P["hash"] = param_hash(P)
        (REPORT / "v3_frozen_params.json").write_text(json.dumps(P, indent=1))
        print("FROZEN", P, flush=True)


if __name__ == "__main__":
    main()
