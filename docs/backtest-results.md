# ORB backtest on real NSE 1-minute data

Opening Range Breakout backtest over seeded Hugging Face minute history
(`xxparthparekhxx/indian-stock-market-minute-data`). Raw candles stay in the
git-ignored `data/historical/` folder.

## Coverage

- Source window seeded: 2025-11-03 through 2026-11-13 (IST), used as volume warmup plus the evaluation range
- Evaluation range: 2026-05-14 through 2026-11-13 (126 sessions with trades)
- Universe: 348 symbols in `data/universe.csv`
- Symbols with local files: 347
- Symbols with at least one trade: 342
- No minute rows in the evaluation window: GUJGASLTD, ICICIPRULI, JBCHEPHARM, LTIM, NATURALGAS (history ends 2026-01-21)
- GMRINFRA has no separate dataset series; the same listing is present as GMRAIRPORT and is counted once

## Parameters

Default ORB params: range 09:15–09:16, trigger on the 09:17 close, volume lookback 5 sessions, volume multiplier 1.0, long and short enabled.

- Time exit: close of the 10:17 candle (60 minutes after entry), otherwise end of day
- Target/stop: +1.0% target, −0.5% stop; if both print in the same minute, the stop is taken; otherwise end of day

PnL is the unweighted sum of per-trade percentage returns. Slippage, brokerage, taxes, and borrow costs are not deducted.

## Results

| Metric | Time exit (60 min) | Target 1% / stop 0.5% |
| --- | ---: | ---: |
| Trades | 4,490 | 4,490 |
| Long / short | 2,489 / 2,001 | 2,489 / 2,001 |
| Hit rate | 49.67% | 36.30% |
| Total PnL | +253.82% | +140.77% |
| Average PnL | +0.0565% | +0.0314% |
| Profit factor | 1.14 | 1.10 |
| Max drawdown | 81.21% | 40.83% |
| Exit reasons | time 4,490 | stop 2,808, target 1,510, eod 172 |
| Split/bonus sessions skipped | 0 | 0 |

Max drawdown is the peak-to-trough decline of the cumulative trade-PnL curve, in percentage points.

Time exit made more total PnL and had a higher hit rate. Target/stop had a smaller drawdown because losses are capped near 0.5% while time exits can lose more before 10:17.

## Checks on real data

- Dataset timestamps are UTC instants. 03:45 UTC is stored and loaded as 09:15 IST. Every trade entered at 09:17 IST.
- Opening range is the 09:15 and 09:16 high/low. The signal uses the 09:17 close. Later bars of the same session are not used for the signal.
- Volume filter compares 09:17 volume with the average 09:17 volume of the prior 5 sessions. A sample ACC trade on 2026-05-14 matched that average (1,735).
- Sessions whose open gaps 35% or more from the prior close are skipped as split/bonus outliers. None were flagged in this window. The publisher states that this dataset is split/bonus adjusted.
- Time exits all closed at 10:17 IST.

## Caveats

- Survivorship: the dataset keeps currently listed names and names that disappeared after the dataset was first built. Stocks delisted earlier are absent, so results can look better than a live universe would have.
- Prices in this extract are split/bonus adjusted by the dataset publisher and are not dividend-adjusted. A live Angel One history pull is typically unadjusted.
- Slippage and transaction costs are ignored. A 0.05% round-trip cost would remove most of the average edge.
- Returns are summed per trade, not a capital-constrained portfolio. Overlapping same-day signals are all counted.
- Five universe symbols have no bars in the evaluation window, and renamed tickers were mapped to the current dataset symbol.

## Files

- `docs/backtest-trades-time.csv` — time-exit trades
- `docs/backtest-trades-target-stop.csv` — target/stop trades
- Seed script: `scripts/seed_historical.py`
- Local candles (not committed): `data/historical/*.parquet`
