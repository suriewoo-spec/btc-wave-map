"""Build as-of count snapshots for every (zigzag base, N) in the grid (causal; no peeking)."""
import sys, time
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent))
from wave.pipeline import precompute_grid

if __name__ == "__main__":
    t = time.time()
    precompute_grid()
    print("done in", round(time.time() - t), "s")
