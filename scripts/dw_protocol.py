"""Write report/dw_protocol.json (pre-declared BEFORE any daily+weekly backtest). Refuses to overwrite."""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P = ROOT / "report" / "dw_protocol.json"

proto = {
    "title": "Daily+Weekly-only wave-count swing strategy (engine dw) validation protocol",
    "written_utc": datetime.now(timezone.utc).isoformat(),
    "status": "pre-declared before ANY dw backtest (no dw result of any kind computed yet)",
    "context": "v1/v2/v3 (4h/1h setups, stops <=12%) all FAILED. dw = decisions only on DAILY and WEEKLY counts, wide stops, long holds, manual execution.",
    "counter": "engine v2 counter (CounterV2) on each timeframe's own bars, frozen settings base ATR 2.0, N 13, top-K 5 (same cached causal snapshots as v3: wave/v3/degrees.snapshots_deg); not re-tuned",
    "data": {
        "BTC_daily": "Bitstamp BTC/USD daily before 2019-09-09, Binance USDT-M perp 1h resampled to UTC days after (wave/v3/data.btc_frames)",
        "BTC_weekly": "that daily resampled to Monday weeks",
        "frozen_data_time": "2026-12-02 12:00 UTC (data/asof.json); only closed bars",
        "funding": "Binance BTCUSDT funding summed per UTC day on the perp segment; 0 on the Bitstamp segment",
        "timing": "daily count at day k usable at the close of day k; weekly count usable when the week has closed (Monday 00:00 UTC) at or before that daily close; orders fill at the NEXT daily open; stops/targets on daily high/low, stop assumed first if both inside one day, gaps fill at the open",
    },
    "variants": {
        "A": {
            "desc": "Daily setups S1 (wave-3), S2 (correction-end continuation), S3 (post-impulse reversal, 2-4 line break), S4 (triangle thrust, b-d line break) = wave/setups.setups_from_counts applied to the DAILY top-K counts; taken only if the WEEKLY top count's implied next direction equals the setup direction. S2 higher-degree trend = weekly top count next_dir.",
            "trigger": "S1/S2 'pivot': daily close beyond the last confirmed daily minor pivot (fixed zigzag 1.5 x ATR_log(30) on daily bars, not tuned); S3/S4 'line': daily close beyond the 2-4 / b-d line in daily-bar coordinates, before the setup deadline",
            "entry": "next daily open after the trigger close",
            "stop": "count invalidation from the setup (S1 wave-1 start, S2 correction end, S3 impulse end, S4 triangle end); if farther than max_stop from entry it is capped at max_stop",
            "targets": "TP1 = daily setup TP1 (Fib); TP2 = the weekly top-count target in the trade direction beyond TP1 that is nearest to the daily setup TP2, else the daily setup TP2",
            "filters": "skip if stop or TP1 on the wrong side of the entry, or reward to TP2 < 1.0 x risk",
            "management": "one position at a time, long and short; same setup key never traded twice; half_tp1=True: half off at TP1, rest at TP2/stop/time; half_tp1=False: whole position to TP2/stop/time; stop never moved; max hold 180 days (exit at that day's close)",
            "grid": {"max_stop": [0.15, 0.25], "half_tp1": [True, False]},
        },
        "B": {"desc": "identical to A but NO weekly filter and S2 without the higher-degree-trend condition (measures weekly's contribution)", "grid": {"max_stop": [0.15, 0.25], "half_tp1": [True, False]}},
        "C": {
            "desc": "Regime: at every daily close, long if weekly AND daily top counts both imply up, short if both imply down, flat otherwise; position changes at the next daily open",
            "stop": "at entry: daily top count invalidation if on the protective side and within 25% of entry, else 25% from entry; fixed (not trailed); after a stop-out stay flat until the regime value changes",
            "grid": "none (1 config)",
        },
        "D": {"desc": "C long-only (flat instead of short)", "grid": "none (1 config)"},
        "n_configs": 10,
    },
    "costs": {"base": "fee 0.05% + slippage 0.02% per side + funding", "sensitivity": "slippage 0.10%/side, reported, not gated"},
    "PRIMARY": {
        "label": "재검증(이미 본 데이터 재사용)",
        "data": "BTC Bitstamp 2014-01 .. 2019-09-08 + Binance perp 2019-09-09 .. frozen data time",
        "folds": "anchored walk-forward: for test year Y+1 in 2017..2026, tune on entries 2014-01-01 .. (Y+1)-01-01, test entries in year Y+1 (2026 = to frozen data time); one position carried across fold boundaries is not allowed to overlap (next fold starts after the last exit)",
        "fold_selection_A_B": "among the 4 grid configs: max profit factor (tie: expectancy) with tune trades >= 3 x tune years; if none >= 1.5 x years; if none the config with most trades (tie PF)",
        "C_D": "no parameters: OOS = the rule run on 2017-01-01 .. frozen time",
        "stitched_OOS": "test-year trades concatenated; equity compounded at 1x, marked to market at daily closes",
        "gate_per_variant": {
            "trades_min": 30,
            "trades_note": "low frequency by design (daily/weekly swing); 30 is a weak sample - stated in the report",
            "expectancy": "> 0 after base costs",
            "pf_min": 1.3,
            "maxdd_1x_max": 0.25,
            "random_entry_percentile_min": 95,
            "random_control": "1000 Monte-Carlo runs. A/B: each OOS trade re-entered at a random daily open of its own test year, same direction, same stop/TP distances, same management and max hold. C/D: each OOS trade re-entered at a random daily open of its own test year, same direction, same holding time (days), same stop distance. Statistic = mean pnl per trade",
            "DSR": "Deflated Sharpe (Bailey & Lopez de Prado) on per-trade returns of the stitched OOS track; N_trials = 510 (previous project estimate 500 + 10 dw configs); trial Sharpe variance = variance of per-trade Sharpe of the 10 dw configs over 2014-01..frozen time; PASS needs DSR probability >= 0.95 (p < 0.05)",
            "PASS": "all six conditions at base costs",
        },
        "also_reported": "per-year OOS table, positive years, slippage 0.10% sensitivity, buy&hold BTC and trend V11 (trend/ results, 4h EMA20/50 long/flat + vol target) on the same OOS years",
    },
    "REFERENCE_altcoins": {
        "coins": ["ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT", "ADAUSDT"],
        "params": "A/B config frozen by the same selection rule on BTC entries 2014-01-01..2022-12-31; C/D fixed",
        "data": "wave/v3/data.coin_frames daily/weekly (spot before first perp bar = warm-up), Binance funding",
        "period": "entries from 14 days after the first perp bar to frozen time",
        "status": "reference only, NOT gated",
    },
    "leverage": "1x/2x/3x isolated, whole equity as margin, liquidation when a trade's MAE >= 1/L - 0.4%; ruin probability = share of 2000 bootstrap trade orderings whose equity ever <= 10%",
    "run_policy": "each test run exactly once; run logged (UTC + protocol hash) in report/dw_run_log.json BEFORE simulation; rerun only with --force and labelled CONTAMINATED; no rule change after results are seen",
}
if P.exists() and "--force" not in sys.argv:
    print("protocol exists; refusing"); sys.exit(1)
body = json.dumps(proto, indent=1, ensure_ascii=False, sort_keys=True)
proto["sha256_16"] = hashlib.sha256(body.encode()).hexdigest()[:16]
P.write_text(json.dumps(proto, indent=1, ensure_ascii=False))
print(proto["written_utc"], proto["sha256_16"])
