# Two-candle momentum backtest on real NSE 1-minute data

Two-candle momentum backtest over the same seeded Hugging Face minute history
used for Opening Range Breakout (`xxparthparekhxx/indian-stock-market-minute-data`).
Raw candles stay in the git-ignored `data/historical/` folder.

## Coverage

- Source window seeded: 2025-11-03 through 2026-11-13 (IST)
- Evaluation range: 2026-05-14 through 2026-11-13 (126 sessions with trades)
- Universe: 348 symbols in `data/universe.csv`
- Symbols with local files: 347
- Symbols with at least one trade: 340
- No minute rows in the evaluation window: GUJGASLTD, ICICIPRULI, JBCHEPHARM, LTIM, NATURALGAS (history ends 2026-01-21)
- HDFCBANK and ICICIBANK have evaluation-window bars but no matching setup
- GMRINFRA has no separate dataset series; the same listing is present as GMRAIRPORT and is counted once

## Parameters

Default two-candle momentum params: first candle 09:15, second candle 09:16, `require_green_red` on, `min_volume_ratio` 1.0, `entry_mode` `next_open`, long and short enabled.

- Long: 09:15 closes green (`close > open`), 09:16 close > 09:15 close, and 09:16 volume > 09:15 volume × `min_volume_ratio`
- Short: 09:15 closes red (`close < open`), 09:16 close < 09:15 close, and the same volume expansion
- Signal is known at the 09:16 close. Entry is the 09:17 open
- Time exit: close of the 10:17 candle (60 minutes after the 09:17 bar), otherwise end of day
- Target/stop: +1.0% target, −0.5% stop from the 09:17 open; if both print in the same minute, the stop is taken; otherwise end of day. The 09:17 bar itself is eligible because the fill is that bar's open

PnL is the unweighted sum of per-trade percentage returns. Gross figures ignore costs. Net figures subtract an assumed round-trip cost of 0.05% or 0.10% from every trade.

## Results

| Metric | Time exit (60 min) | Target 1% / stop 0.5% |
| --- | ---: | ---: |
| Trades | 3,912 | 3,912 |
| Long / short | 2,016 / 1,896 | 2,016 / 1,896 |
| Hit rate | 47.75% | 34.53% |
| Total PnL | +145.92% | +30.35% |
| Average PnL | +0.0373% | +0.0078% |
| Profit factor | 1.10 | 1.02 |
| Max drawdown | 60.17% | 67.68% |
| Exit reasons | time 3,912 | stop 2,526, target 1,269, eod 117 |
| Split/bonus sessions skipped | 0 | 0 |

Max drawdown is the peak-to-trough decline of the cumulative trade-PnL curve, in percentage points.

Time exit made more total PnL and had a higher hit rate. Target/stop finished only slightly above flat before costs, and its drawdown was larger than the time-exit drawdown.

## Net of assumed costs

| Metric | Time exit, 0.05% | Time exit, 0.10% | Target/stop, 0.05% | Target/stop, 0.10% |
| --- | ---: | ---: | ---: | ---: |
| Hit rate | 45.94% | 43.74% | 34.48% | 34.30% |
| Total PnL | −49.68% | −245.28% | −165.25% | −360.85% |
| Average PnL | −0.0127% | −0.0627% | −0.0422% | −0.0922% |
| Profit factor | 0.97 | 0.86 | 0.88 | 0.76 |
| Max drawdown | 206.51% | 372.19% | 193.85% | 371.65% |

The gross average edge is smaller than 0.05% per trade in both exit modes, so a 0.05% round-trip cost turns both results negative.

## Long vs short

| Slice | Trades | Hit rate | Total PnL | Avg PnL | Profit factor | Max drawdown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Time, long | 2,016 | 46.53% | +160.18% | +0.0795% | 1.20 | 54.93% |
| Time, short | 1,896 | 49.05% | −14.26% | −0.0075% | 0.98 | 136.92% |
| Time, long, net 0.05% | 2,016 | 44.99% | +59.38% | +0.0295% | 1.07 | 91.38% |
| Time, short, net 0.05% | 1,896 | 46.94% | −109.06% | −0.0575% | 0.86 | 210.58% |
| Target/stop, long | 2,016 | 32.79% | −33.59% | −0.0167% | 0.95 | 72.08% |
| Target/stop, short | 1,896 | 36.39% | +63.94% | +0.0337% | 1.11 | 52.38% |
| Target/stop, long, net 0.05% | 2,016 | 32.74% | −134.39% | −0.0667% | 0.82 | 152.58% |
| Target/stop, short, net 0.05% | 1,896 | 36.34% | −30.86% | −0.0163% | 0.95 | 94.25% |

On the 60-minute exit, longs produced the gross profit and shorts lost money. On target/stop, shorts were the profitable side before costs. After 0.05% round-trip cost, only time-exit longs stayed positive.

## Per-month breakdown

May starts on 2026-05-14 and November ends on 2026-11-13, so those months are partial.

### Time exit, gross

| Month | Trades | Long / short | Hit rate | Total PnL | Avg PnL | Profit factor |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-05 | 364 | 177 / 187 | 50.82% | +24.18% | +0.0664% | 1.17 |
| 2026-06 | 618 | 336 / 282 | 40.61% | −39.31% | −0.0636% | 0.86 |
| 2026-07 | 723 | 359 / 364 | 47.03% | +3.02% | +0.0042% | 1.01 |
| 2026-08 | 722 | 363 / 359 | 49.86% | +30.15% | +0.0418% | 1.13 |
| 2026-09 | 680 | 357 / 323 | 45.74% | −14.56% | −0.0214% | 0.95 |
| 2026-10 | 552 | 288 / 264 | 49.82% | +69.02% | +0.1250% | 1.31 |
| 2026-11 | 253 | 136 / 117 | 57.71% | +73.42% | +0.2902% | 1.83 |

### Time exit, net of 0.05%

| Month | Hit rate | Total PnL | Avg PnL | Profit factor |
| --- | ---: | ---: | ---: | ---: |
| 2026-05 | 50.00% | +5.98% | +0.0164% | 1.04 |
| 2026-06 | 38.83% | −70.21% | −0.1136% | 0.77 |
| 2026-07 | 45.64% | −33.13% | −0.0458% | 0.89 |
| 2026-08 | 47.78% | −5.95% | −0.0082% | 0.98 |
| 2026-09 | 43.53% | −48.56% | −0.0714% | 0.83 |
| 2026-10 | 48.01% | +41.42% | +0.0750% | 1.18 |
| 2026-11 | 54.94% | +60.77% | +0.2402% | 1.65 |

### Target/stop, gross

| Month | Trades | Long / short | Hit rate | Total PnL | Avg PnL | Profit factor |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-05 | 364 | 177 / 187 | 36.81% | +17.50% | +0.0481% | 1.15 |
| 2026-06 | 618 | 336 / 282 | 28.96% | −48.39% | −0.0783% | 0.78 |
| 2026-07 | 723 | 359 / 364 | 35.96% | +16.86% | +0.0233% | 1.07 |
| 2026-08 | 722 | 363 / 359 | 36.01% | +18.45% | +0.0256% | 1.08 |
| 2026-09 | 680 | 357 / 323 | 35.29% | +13.35% | +0.0196% | 1.06 |
| 2026-10 | 552 | 288 / 264 | 34.06% | +5.31% | +0.0096% | 1.03 |
| 2026-11 | 253 | 136 / 117 | 35.57% | +7.27% | +0.0287% | 1.09 |

### Target/stop, net of 0.05%

| Month | Hit rate | Total PnL | Avg PnL | Profit factor |
| --- | ---: | ---: | ---: | ---: |
| 2026-05 | 36.54% | −0.70% | −0.0019% | 0.99 |
| 2026-06 | 28.80% | −79.29% | −0.1283% | 0.67 |
| 2026-07 | 35.96% | −19.29% | −0.0267% | 0.92 |
| 2026-08 | 36.01% | −17.65% | −0.0244% | 0.93 |
| 2026-09 | 35.29% | −20.65% | −0.0304% | 0.91 |
| 2026-10 | 34.06% | −22.29% | −0.0404% | 0.89 |
| 2026-11 | 35.57% | −5.38% | −0.0213% | 0.94 |

June was the weakest month in both exit modes. October and November carried most of the time-exit gross profit. After 0.05% cost, target/stop was negative in every month.

## Comparison with ORB

Same universe, same evaluation window, same exit rules. ORB figures are from `docs/backtest-results.md`. ORB net figures subtract the same assumed costs from `docs/backtest-trades-time.csv` and `docs/backtest-trades-target-stop.csv`.

| Metric | TCM time | ORB time | TCM target/stop | ORB target/stop |
| --- | ---: | ---: | ---: | ---: |
| Trades | 3,912 | 4,490 | 3,912 | 4,490 |
| Hit rate | 47.75% | 49.67% | 34.53% | 36.30% |
| Total PnL | +145.92% | +253.82% | +30.35% | +140.77% |
| Average PnL | +0.0373% | +0.0565% | +0.0078% | +0.0314% |
| Profit factor | 1.10 | 1.14 | 1.02 | 1.10 |
| Max drawdown | 60.17% | 81.21% | 67.68% | 40.83% |
| Total PnL net 0.05% | −49.68% | +29.32% | −165.25% | −83.73% |
| Total PnL net 0.10% | −245.28% | −195.18% | −360.85% | −308.23% |

ORB produced more trades, a higher hit rate, and a larger gross total in both exit modes. Two-candle momentum had a smaller time-exit drawdown than ORB, and a larger target/stop drawdown. After 0.05% round-trip cost, ORB time exit stayed slightly positive while two-candle momentum did not.

## Checks on real data

- Dataset timestamps are UTC instants. 03:45 UTC is stored and loaded as 09:15 IST. Every trade entered at 09:17 IST.
- The signal uses only the 09:15 and 09:16 candles. The 09:17 close and later bars are not used to decide the side.
- Entry is the 09:17 open. No trade entered before 09:17.
- Time exits all closed at 10:17 IST.
- Sessions whose open gaps 35% or more from the prior close are skipped as split/bonus outliers. None were flagged in this window. The publisher states that this dataset is split/bonus adjusted.

## Caveats

- Survivorship: the dataset keeps currently listed names and names that disappeared after the dataset was first built. Stocks delisted earlier are absent, so results can look better than a live universe would have.
- Prices in this extract are split/bonus adjusted by the dataset publisher and are not dividend-adjusted. A live Angel One history pull is typically unadjusted.
- The assumed 0.05% and 0.10% round-trip costs are flat percentages, not a broker schedule. Slippage, taxes, and borrow costs are not modeled separately.
- Returns are summed per trade, not a capital-constrained portfolio. Overlapping same-day signals are all counted.
- Five universe symbols have no bars in the evaluation window, and renamed tickers were mapped to the current dataset symbol.
- A fill at the printed 09:17 open assumes that price was available. The open can gap from the 09:16 close.
- Target/stop on the entry bar uses that minute's high and low after the open. If both the stop and the target print in the same minute, the stop is counted.

## Files

- `docs/backtest-two-candle-trades-time.csv` — time-exit trades
- `docs/backtest-two-candle-trades-target-stop.csv` — target/stop trades
- ORB comparison: `docs/backtest-results.md`
- Seed script: `scripts/seed_historical.py`
- Local candles (not committed): `data/historical/*.parquet`
