from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from app.backtest.engine import Backtester
from app.models import Candle, Side
from app.strategies.registry import get_strategy, list_strategies
from app.strategies.two_candle_momentum import TwoCandleMomentum

IST = ZoneInfo("Asia/Kolkata")
UTC = ZoneInfo("UTC")


def _bar(
    day: int,
    hour: int,
    minute: int,
    o: float,
    h: float,
    l: float,
    c: float,
    v: float,
    tz=IST,
    month: int = 6,
) -> Candle:
    return Candle(
        symbol="TEST",
        ts=datetime(2026, month, day, hour, minute, tzinfo=tz),
        open=o,
        high=h,
        low=l,
        close=c,
        volume=v,
    )


def _long_session(day: int = 4) -> list[Candle]:
    return [
        _bar(day, 9, 15, 100, 101, 99.5, 100.8, 1000),
        _bar(day, 9, 16, 100.8, 102, 100.6, 101.4, 1500),
        _bar(day, 9, 17, 101.5, 102.2, 101.2, 101.8, 900),
        _bar(day, 10, 17, 101.8, 103, 101.5, 102.6, 700),
        _bar(day, 15, 20, 102.6, 103, 102, 102.8, 400),
    ]


def _short_session(day: int = 4) -> list[Candle]:
    return [
        _bar(day, 9, 15, 100, 100.4, 99, 99.2, 1000),
        _bar(day, 9, 16, 99.2, 99.3, 98.4, 98.6, 1600),
        _bar(day, 9, 17, 98.5, 98.8, 97.9, 98.1, 800),
        _bar(day, 10, 17, 98.1, 98.4, 97.2, 97.5, 600),
        _bar(day, 15, 20, 97.5, 97.8, 97.0, 97.2, 300),
    ]


def test_registry_lists_two_candle_momentum():
    names = {row["name"] for row in list_strategies()}
    assert "two_candle_momentum" in names
    strat = get_strategy("two_candle_momentum")
    assert strat.params["require_green_red"] is True
    assert strat.params["min_volume_ratio"] == 1.0
    assert strat.params["entry_mode"] == "next_open"


def test_long_signal_uses_both_candles():
    strat = TwoCandleMomentum()
    signal = strat.on_candle("TEST", _long_session())
    assert signal is not None
    assert signal.side == Side.LONG
    assert signal.time.astimezone(IST).strftime("%H:%M") == "09:17"
    assert signal.meta["first_close"] == 100.8
    assert signal.meta["first_volume"] == 1000
    assert signal.meta["second_close"] == 101.4
    assert signal.meta["second_volume"] == 1500
    assert signal.volume_ratio == 1.5
    assert signal.trigger_price == 101.5


def test_short_signal_is_the_mirror():
    strat = TwoCandleMomentum()
    signal = strat.on_candle("TEST", _short_session())
    assert signal is not None
    assert signal.side == Side.SHORT
    assert signal.meta["first_close"] == 99.2
    assert signal.meta["second_close"] == 98.6
    assert signal.meta["second_volume"] == 1600
    assert signal.trigger_price == 98.5


def test_no_long_when_first_candle_is_red():
    candles = [
        _bar(4, 9, 15, 101, 101.2, 100, 100.4, 1000),
        _bar(4, 9, 16, 100.4, 101.5, 100.3, 101.0, 1500),
        _bar(4, 9, 17, 101.1, 101.4, 100.9, 101.2, 800),
    ]
    assert TwoCandleMomentum().on_candle("TEST", candles) is None


def test_no_signal_when_volume_does_not_expand():
    candles = _long_session()
    candles[1] = _bar(4, 9, 16, 100.8, 102, 100.6, 101.4, 1000)
    assert TwoCandleMomentum().on_candle("TEST", candles) is None


def test_min_volume_ratio_filters_weak_expansion():
    candles = _long_session()
    candles[1] = _bar(4, 9, 16, 100.8, 102, 100.6, 101.4, 1200)
    assert TwoCandleMomentum({"min_volume_ratio": 1.5}).on_candle("TEST", candles) is None
    signal = TwoCandleMomentum({"min_volume_ratio": 1.1}).on_candle("TEST", candles)
    assert signal is not None
    assert signal.side == Side.LONG


def test_require_green_red_can_be_disabled():
    candles = [
        _bar(4, 9, 15, 101, 101.2, 100, 100.4, 1000),
        _bar(4, 9, 16, 100.4, 101.5, 100.3, 101.0, 1500),
        _bar(4, 9, 17, 101.1, 101.4, 100.9, 101.2, 800),
    ]
    assert TwoCandleMomentum({"require_green_red": True}).on_candle("TEST", candles) is None
    signal = TwoCandleMomentum({"require_green_red": False}).on_candle("TEST", candles)
    assert signal is not None
    assert signal.side == Side.LONG


def test_allow_short_false_suppresses_short():
    assert TwoCandleMomentum({"allow_short": False}).on_candle("TEST", _short_session()) is None


def test_later_bars_do_not_change_signal():
    base = _long_session()
    changed = list(base)
    changed[2] = _bar(4, 9, 17, 101.5, 120, 80, 80.0, 90000)
    changed.append(_bar(4, 9, 20, 80, 130, 70, 125, 50000))
    strat = TwoCandleMomentum()
    first = strat.on_candle("TEST", base)
    second = strat.on_candle("TEST", changed)
    assert first is not None and second is not None
    assert first.side == second.side == Side.LONG
    assert first.meta["second_close"] == second.meta["second_close"]
    # Entry open is unchanged when only later prices move.
    assert second.trigger_price == 101.5


def test_backtest_enters_at_0917_open_not_before():
    bt = Backtester(strategy="two_candle_momentum", exit_mode="time", hold_minutes=60)
    result = bt.run({"TEST": _long_session()})
    assert result.trade_count == 1
    trade = result.trades[0]
    assert trade.entry_price == 101.5
    assert trade.entry_time.astimezone(IST).strftime("%H:%M") == "09:17"
    assert trade.entry_time.astimezone(IST).strftime("%H:%M") >= "09:17"
    assert trade.reason == "time"
    assert trade.exit_time.astimezone(IST).strftime("%H:%M") == "10:17"
    assert trade.exit_price == 102.6
    assert trade.side == Side.LONG


def test_backtest_short_enters_at_0917_open():
    bt = Backtester(strategy="two_candle_momentum", exit_mode="time", hold_minutes=60)
    result = bt.run({"TEST": _short_session()})
    assert result.trade_count == 1
    trade = result.trades[0]
    assert trade.side == Side.SHORT
    assert trade.entry_price == 98.5
    assert trade.entry_time.astimezone(IST).strftime("%H:%M") == "09:17"
    # Short PnL uses the decline from the 09:17 open to the 10:17 close.
    assert trade.exit_price == 97.5
    assert trade.pnl_pct > 0


def test_missing_0917_bar_skips_trade():
    candles = [
        _bar(4, 9, 15, 100, 101, 99.5, 100.8, 1000),
        _bar(4, 9, 16, 100.8, 102, 100.6, 101.4, 1500),
        _bar(4, 9, 18, 101.5, 102, 101, 101.6, 700),
    ]
    bt = Backtester(strategy="two_candle_momentum", exit_mode="time")
    assert bt.run({"TEST": candles}).trade_count == 0


def test_target_stop_can_exit_on_entry_bar():
    candles = _long_session()
    # Entry at 101.5. A 0.5% stop is 100.9925. The entry bar trades through it.
    candles[2] = _bar(4, 9, 17, 101.5, 101.6, 100.5, 101.0, 900)
    bt = Backtester(
        strategy="two_candle_momentum",
        exit_mode="target_stop",
        target_pct=1.0,
        stop_pct=0.5,
    )
    result = bt.run({"TEST": candles})
    assert result.trade_count == 1
    assert result.trades[0].reason == "stop"
    assert result.trades[0].entry_price == 101.5


def test_utc_timestamps_match_ist_open():
    candles = [
        _bar(4, 3, 45, 100, 101, 99.5, 100.8, 1000, tz=UTC),
        _bar(4, 3, 46, 100.8, 102, 100.6, 101.4, 1500, tz=UTC),
        _bar(4, 3, 47, 101.5, 102.2, 101.2, 101.8, 900, tz=UTC),
        _bar(4, 4, 47, 101.8, 103, 101.5, 102.6, 700, tz=UTC),
    ]
    assert candles[0].ts.astimezone(IST).strftime("%H:%M") == "09:15"
    signal = TwoCandleMomentum().on_candle("TEST", candles)
    assert signal is not None
    assert signal.side == Side.LONG
    bt = Backtester(strategy="two_candle_momentum", exit_mode="time", hold_minutes=60)
    trade = bt.run({"TEST": candles}).trades[0]
    assert trade.entry_time.astimezone(IST).strftime("%H:%M") == "09:17"
    assert trade.entry_price == 101.5


def test_next_close_entry_uses_0917_close():
    bt = Backtester(
        strategy="two_candle_momentum",
        params={"entry_mode": "next_close"},
        exit_mode="time",
        hold_minutes=60,
    )
    trade = bt.run({"TEST": _long_session()}).trades[0]
    assert trade.entry_price == 101.8
    assert trade.entry_time.astimezone(IST).strftime("%H:%M") == "09:17"
