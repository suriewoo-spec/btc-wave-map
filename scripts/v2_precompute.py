"""Engine v2: causal count snapshots for the TRAIN grid (Binance 4h + Bitstamp daily)."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from wave.pipeline import GRID_BASE, GRID_N  # noqa: E402
from wave.v2 import precompute_v2  # noqa: E402

if __name__ == "__main__":
    t = time.time()
    precompute_v2([("train", b, n) for b in GRID_BASE for n in GRID_N], workers=9)
    print("done in", round(time.time() - t), "s")
