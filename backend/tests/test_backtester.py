from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app.backtest.engine import Backtester
from app.backtest.loaders import load_candles_csv
from app.models import Candle
from app.strategies.orb import OpeningRangeBreakout

IST = ZoneInfo("Asia/Kolkata")
FIXTURE = Path(__file__).parent / "fixtures" / "orb_sample.csv"


def test_backtester_produces_trades_and_equity():
    data = load_candles_csv(FIXTURE)
    bt = Backtester(
        strategy="opening_range_breakout",
        params={"volume_lookback_days": 1, "volume_mult": 0.5},
        exit_mode="time",
        hold_minutes=60,
    )
    start = datetime(2024, 6, 3, tzinfo=IST)
    end = datetime(2024, 6, 5, 23, 59, tzinfo=IST)
    result = bt.run(data, start=start, end=end)
    assert result.trade_count >= 1
    assert 0.0 <= result.hit_rate <= 1.0
    assert len(result.equity_curve) >= 2
    assert result.signals_per_day
    assert result.max_drawdown_pct >= 0
    assert result.exit_mode == "time"


def test_backtester_target_stop_exit():
    data = load_candles_csv(FIXTURE)
    bt = Backtester(
        strategy="opening_range_breakout",
        params={"volume_lookback_days": 1, "volume_mult": 0.5},
        exit_mode="target_stop",
        target_pct=0.2,
        stop_pct=0.2,
    )
    result = bt.run(data)
    assert result.trade_count >= 1
    assert all(t.reason in {"target", "stop", "eod", "time"} for t in result.trades)


def _bar(day: int, hour: int, minute: int, o: float, h: float, l: float, c: float, v: float) -> Candle:
    return Candle(
        symbol="TEST",
        ts=datetime(2024, 6, day, hour, minute, tzinfo=IST),
        open=o,
        high=h,
        low=l,
        close=c,
        volume=v,
    )


def test_orb_uses_0915_0916_range_and_0917_close():
    candles = [
        _bar(3, 9, 15, 100, 101, 99, 100.5, 1000),
        _bar(3, 9, 16, 100.5, 102, 100, 101, 1000),
        _bar(3, 9, 17, 101, 103, 101, 102.5, 1000),
        _bar(4, 9, 15, 100, 101, 99.5, 100.2, 800),
        _bar(4, 9, 16, 100.2, 101.5, 100, 101, 800),
        _bar(4, 9, 17, 101, 104, 101, 103, 2000),
        # A later break of the range must not create the signal.
        _bar(4, 9, 18, 103, 110, 103, 109, 9000),
        _bar(4, 10, 17, 109, 109.5, 108, 108.5, 500),
    ]
    strat = OpeningRangeBreakout({"volume_lookback_days": 1, "volume_mult": 1.0})
    signal = strat.on_candle("TEST", candles)
    assert signal is not None
    assert signal.time.astimezone(IST).strftime("%H:%M") == "09:17"
    assert signal.range_high == 101.5
    assert signal.range_low == 99.5
    assert signal.trigger_price == 103
    assert signal.meta["avg_volume"] == 1000


def test_later_bars_do_not_change_0917_signal():
    base = [
        _bar(3, 9, 15, 100, 101, 99, 100.5, 1000),
        _bar(3, 9, 16, 100.5, 102, 100, 101, 1000),
        _bar(3, 9, 17, 101, 101.2, 100.8, 101.0, 500),
        _bar(4, 9, 15, 100, 101, 99.5, 100.2, 800),
        _bar(4, 9, 16, 100.2, 101.5, 100, 101, 800),
        _bar(4, 9, 17, 101, 101.4, 100.9, 101.2, 2000),
    ]
    future = base + [_bar(4, 9, 20, 101, 120, 90, 119, 50000)]
    bt = Backtester(
        strategy="opening_range_breakout",
        params={"volume_lookback_days": 1, "volume_mult": 1.0},
        exit_mode="time",
        hold_minutes=60,
    )
    # 9:17 close stays inside the opening range, so a later spike is not a signal.
    assert bt.run({"TEST": future}).trade_count == 0


def test_time_exit_uses_hold_minutes():
    candles = [
        _bar(3, 9, 15, 100, 101, 99, 100.5, 1000),
        _bar(3, 9, 16, 100.5, 102, 100, 101, 1000),
        _bar(3, 9, 17, 101, 103, 101, 102.5, 1500),
        _bar(4, 9, 15, 100, 101, 99.5, 100.2, 800),
        _bar(4, 9, 16, 100.2, 101.5, 100, 101, 800),
        _bar(4, 9, 17, 101, 104, 101, 103, 2000),
        _bar(4, 10, 17, 103, 106, 102, 105, 500),
        _bar(4, 15, 20, 105, 107, 104, 106, 500),
    ]
    bt = Backtester(
        strategy="opening_range_breakout",
        params={"volume_lookback_days": 1, "volume_mult": 1.0},
        exit_mode="time",
        hold_minutes=60,
    )
    result = bt.run({"TEST": candles})
    assert result.trade_count == 1
    trade = result.trades[0]
    assert trade.reason == "time"
    assert trade.exit_time.astimezone(IST).strftime("%H:%M") == "10:17"
    assert trade.exit_price == 105
    assert trade.entry_price == 103


def test_target_stop_hits_stop_before_target_on_same_bar():
    candles = [
        _bar(3, 9, 17, 100, 100, 100, 100, 1000),
        _bar(4, 9, 15, 100, 101, 99.5, 100.2, 800),
        _bar(4, 9, 16, 100.2, 101.5, 100, 101, 800),
        _bar(4, 9, 17, 101, 104, 101, 103, 2000),
        _bar(4, 9, 18, 103, 110, 90, 100, 500),
    ]
    # Need prior-day volume at 9:17. Day 3 has no range, so add a prior session.
    candles = [
        _bar(3, 9, 15, 100, 101, 99, 100.5, 1000),
        _bar(3, 9, 16, 100.5, 102, 100, 101, 1000),
        _bar(3, 9, 17, 101, 103, 101, 102.5, 1000),
    ] + candles[1:]
    bt = Backtester(
        strategy="opening_range_breakout",
        params={"volume_lookback_days": 1, "volume_mult": 1.0},
        exit_mode="target_stop",
        target_pct=1.0,
        stop_pct=0.5,
    )
    result = bt.run({"TEST": candles})
    assert result.trade_count == 1
    assert result.trades[0].reason == "stop"


def test_split_session_is_skipped():
    candles = [
        _bar(3, 9, 15, 100, 101, 99, 100.5, 1000),
        _bar(3, 9, 16, 100.5, 102, 100, 101, 1000),
        _bar(3, 9, 17, 101, 103, 101, 102.5, 1000),
        _bar(4, 9, 15, 50, 51, 49, 50, 800),
        _bar(4, 9, 16, 50, 50.5, 49.5, 50.2, 800),
        _bar(4, 9, 17, 50.2, 52, 50, 51.5, 4000),
        _bar(4, 10, 17, 51.5, 52, 51, 51.8, 500),
    ]
    bt = Backtester(
        strategy="opening_range_breakout",
        params={"volume_lookback_days": 1, "volume_mult": 0.5},
        exit_mode="time",
    )
    result = bt.run({"TEST": candles})
    assert result.skipped_split_sessions == 1
    assert result.trade_count == 0
