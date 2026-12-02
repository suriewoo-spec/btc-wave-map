"""Engine v3: multi-timeframe nested NEoWave counter (weekly -> daily -> 4h -> 1h).

Modules: data (multi-TF data, BTC + holdout altcoins), degrees (causal per-degree count
snapshots), nest (slot mapping, nesting score, multi-degree scenarios), setups3 (1h entry in
the parent direction, higher-degree targets), bt3 (backtest + pooled metrics), signal3
(current_signal_v3)."""
