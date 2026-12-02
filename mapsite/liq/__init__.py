"""청산맵 (estimated liquidation map) for 파동 지도.

sources.py  public, key-less data that also works from US GitHub runners (OKX, Gate.io,
            data.binance.vision daily files, Hyperliquid); each source optional
state.py    small rolling state in docs/liq_state/ (committed) so every 4h run appends
model.py    OI-increase -> new positions -> leverage tiers -> liquidation price bins (estimate),
            clusters, imbalance, validation against Gate.io actual hourly liquidations
hyper.py    Hyperliquid real positions (top N leaderboard addresses, not all)
build.py    glue: build_liq(...) -> dict embedded in data.json["liq"]

Information only: estimates, not real orders, not a direction forecast.
"""
