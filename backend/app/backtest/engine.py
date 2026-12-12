from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Literal
from zoneinfo import ZoneInfo

from app.backtest.loaders import flagged_split_sessions, frame_to_candles, iter_symbol_frames
from app.data.candles import floor_to_minute
from app.models import BacktestResult, Candle, Side, Signal, TradeResult
from app.strategies.base import Strategy
from app.strategies.orb import OpeningRangeBreakout
from app.strategies.registry import get_strategy

IST = ZoneInfo("Asia/Kolkata")


def _ist_date(ts: datetime) -> date:
    if ts.tzinfo is None:
        return ts.date()
    return ts.astimezone(IST).date()


def _ist_time(ts: datetime):
    if ts.tzinfo is None:
        return ts.time()
    return ts.astimezone(IST).time()


class Backtester:
    """Run a Strategy over historical 1-min candles with simple exits."""

    def __init__(
        self,
        strategy: Strategy | str,
        params: dict[str, Any] | None = None,
        exit_mode: Literal["time", "target_stop"] = "time",
        hold_minutes: int = 60,
        target_pct: float = 1.0,
        stop_pct: float = 0.5,
    ) -> None:
        if isinstance(strategy, str):
            self.strategy = get_strategy(strategy, params)
        else:
            self.strategy = strategy
            if params:
                self.strategy.params.update(params)
        self.exit_mode = exit_mode
        self.hold_minutes = hold_minutes
        self.target_pct = target_pct
        self.stop_pct = stop_pct

    def run(
        self,
        data: dict[str, list[Candle]],
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> BacktestResult:
        trades: list[TradeResult] = []
        signals_per_day: dict[str, int] = defaultdict(int)
        skipped = 0
        symbols_used = 0

        for symbol, candles in data.items():
            if not candles:
                continue
            symbols_used += 1
            sym_trades, sym_signals, sym_skipped = self._run_symbol(symbol, candles, start, end)
            trades.extend(sym_trades)
            skipped += sym_skipped
            for day, count in sym_signals.items():
                signals_per_day[day] += count

        return self._summarize(trades, signals_per_day, start, end, skipped, symbols_used)

    def run_path(
        self,
        path: Path,
        start: datetime | None = None,
        end: datetime | None = None,
        symbols: Iterable[str] | None = None,
    ) -> BacktestResult:
        """Backtest a file or directory one symbol at a time."""
        wanted = set(symbols) if symbols else None
        trades: list[TradeResult] = []
        signals_per_day: dict[str, int] = defaultdict(int)
        skipped = 0
        symbols_used = 0

        for symbol, frame in iter_symbol_frames(Path(path)):
            if wanted is not None and symbol not in wanted:
                continue
            candles = frame_to_candles(frame).get(symbol, [])
            if not candles:
                continue
            symbols_used += 1
            sym_trades, sym_signals, sym_skipped = self._run_symbol(symbol, candles, start, end)
            trades.extend(sym_trades)
            skipped += sym_skipped
            for day, count in sym_signals.items():
                signals_per_day[day] += count

        return self._summarize(trades, signals_per_day, start, end, skipped, symbols_used)

    def _run_symbol(
        self,
        symbol: str,
        candles: list[Candle],
        start: datetime | None,
        end: datetime | None,
    ) -> tuple[list[TradeResult], dict[str, int], int]:
        candles = sorted(candles, key=lambda c: c.ts)
        if end is not None:
            candles = [c for c in candles if c.ts <= end]
        if not candles:
            return [], {}, 0

        by_day: dict[date, list[Candle]] = defaultdict(list)
        for c in candles:
            by_day[_ist_date(c.ts)].append(c)

        flagged = flagged_split_sessions(candles)
        start_day = _ist_date(start) if start else None
        end_day = _ist_date(end) if end else None

        trades: list[TradeResult] = []
        signals_per_day: dict[str, int] = defaultdict(int)
        skipped = 0
        history: list[Candle] = []
        volume_history: list[Candle] = []
        trigger_hm = str(self.strategy.params.get("trigger_minute", "09:17"))
        try:
            trig_h, trig_m = (int(x) for x in trigger_hm.split(":")[:2])
        except ValueError:
            trig_h, trig_m = 9, 17

        for day in sorted(by_day):
            day_candles = by_day[day]
            in_window = (start_day is None or day >= start_day) and (end_day is None or day <= end_day)
            use_compact = isinstance(self.strategy, OpeningRangeBreakout)
            if not getattr(self.strategy, "needs_history", True):
                prior = []
            else:
                prior = volume_history if use_compact else history
            keep_history = getattr(self.strategy, "needs_history", True)
            if in_window and day in flagged:
                skipped += 1
                if keep_history:
                    history.extend(day_candles)
                    volume_history.extend(
                        c
                        for c in day_candles
                        if (_ist_time(c.ts).hour, _ist_time(c.ts).minute) == (trig_h, trig_m)
                    )
                continue
            if not in_window:
                if keep_history:
                    history.extend(day_candles)
                    volume_history.extend(
                        c
                        for c in day_candles
                        if (_ist_time(c.ts).hour, _ist_time(c.ts).minute) == (trig_h, trig_m)
                    )
                continue

            signal = self._signal_without_lookahead(symbol, day_candles, prior)
            if keep_history:
                history.extend(day_candles)
                volume_history.extend(
                    c
                    for c in day_candles
                    if (_ist_time(c.ts).hour, _ist_time(c.ts).minute) == (trig_h, trig_m)
                )
            if signal is None:
                continue
            signal = self.strategy.prepare_entry(signal, day_candles)
            if signal is None:
                continue
            if _ist_date(signal.time) != day:
                continue
            signals_per_day[str(day)] += 1
            trade = self._simulate_trade(signal, day_candles)
            if trade:
                trades.append(trade)

        return trades, dict(signals_per_day), skipped

    def _signal_without_lookahead(
        self,
        symbol: str,
        day_candles: list[Candle],
        prior: list[Candle],
    ) -> Signal | None:
        """Evaluate using only bars available when the signal minute closes."""
        trigger_hm = None
        if isinstance(self.strategy, OpeningRangeBreakout) or hasattr(self.strategy, "signal_on_day"):
            trigger_hm = str(self.strategy.params.get("trigger_minute", "09:17"))
        elif "trigger_minute" in self.strategy.params:
            trigger_hm = str(self.strategy.params["trigger_minute"])

        visible_day = day_candles
        if trigger_hm:
            hh, mm = (int(x) for x in trigger_hm.split(":")[:2])
            visible_day = [
                c
                for c in day_candles
                if (_ist_time(c.ts).hour, _ist_time(c.ts).minute) <= (hh, mm)
            ]

        history = prior + visible_day
        if isinstance(self.strategy, OpeningRangeBreakout):
            return self.strategy.signal_on_day(symbol, visible_day, history)
        signal_on_day = getattr(type(self.strategy), "signal_on_day", None)
        if callable(signal_on_day):
            return self.strategy.signal_on_day(symbol, visible_day, history)
        return self.strategy.on_candle(symbol, history)

    def _summarize(
        self,
        trades: list[TradeResult],
        signals_per_day: dict[str, int],
        start: datetime | None,
        end: datetime | None,
        skipped: int,
        symbols_used: int,
    ) -> BacktestResult:
        trades = sorted(trades, key=lambda t: (t.exit_time, t.entry_time, t.symbol))
        equity = 0.0
        peak = 0.0
        max_dd = 0.0
        equity_curve: list[dict[str, Any]] = [{"ts": None, "equity": 0.0}]
        gross_profit = 0.0
        gross_loss = 0.0
        for trade in trades:
            equity += trade.pnl_pct
            if trade.pnl_pct > 0:
                gross_profit += trade.pnl_pct
            elif trade.pnl_pct < 0:
                gross_loss += -trade.pnl_pct
            peak = max(peak, equity)
            max_dd = max(max_dd, peak - equity)
            equity_curve.append({"ts": trade.exit_time.isoformat(), "equity": round(equity, 4)})

        wins = sum(1 for t in trades if t.pnl_pct > 0)
        hit_rate = (wins / len(trades)) if trades else 0.0
        avg_pnl = (equity / len(trades)) if trades else 0.0
        if gross_loss > 0:
            profit_factor = gross_profit / gross_loss
        elif gross_profit > 0:
            profit_factor = None
        else:
            profit_factor = 0.0

        start_s = start.date().isoformat() if start else ""
        end_s = end.date().isoformat() if end else ""
        if not start_s and trades:
            start_s = min(t.entry_time for t in trades).date().isoformat()
        if not end_s and trades:
            end_s = max(t.exit_time for t in trades).date().isoformat()

        return BacktestResult(
            strategy=self.strategy.name,
            params=dict(self.strategy.params),
            start_date=start_s,
            end_date=end_s,
            trades=trades,
            signals_per_day=dict(signals_per_day),
            hit_rate=round(hit_rate, 4),
            total_pnl_pct=round(equity, 4),
            equity_curve=equity_curve,
            trade_count=len(trades),
            avg_pnl_pct=round(avg_pnl, 4),
            profit_factor=round(profit_factor, 4) if profit_factor is not None else None,
            max_drawdown_pct=round(max_dd, 4),
            exit_mode=self.exit_mode,
            skipped_split_sessions=skipped,
            symbols=symbols_used,
        )

    def _simulate_trade(self, signal: Signal, day_candles: list[Candle]) -> TradeResult | None:
        entry = signal.trigger_price
        entry_time = signal.time
        include_entry_bar = bool(signal.meta.get("include_entry_bar"))
        if include_entry_bar:
            after = [c for c in day_candles if c.ts >= entry_time]
        else:
            after = [c for c in day_candles if c.ts > entry_time]
        if not after:
            return None

        side = signal.side
        exit_price = after[-1].close
        exit_time = after[-1].ts
        reason = "eod"

        if self.exit_mode == "time":
            deadline = entry_time + timedelta(minutes=self.hold_minutes)
            for c in after:
                if c.ts >= deadline:
                    exit_price = c.close
                    exit_time = c.ts
                    reason = "time"
                    break
            else:
                exit_price = after[-1].close
                exit_time = after[-1].ts
                reason = "eod"
        else:
            target = entry * (1 + self.target_pct / 100) if side == Side.LONG else entry * (
                1 - self.target_pct / 100
            )
            stop = entry * (1 - self.stop_pct / 100) if side == Side.LONG else entry * (
                1 + self.stop_pct / 100
            )
            for c in after:
                if side == Side.LONG:
                    hit_stop = c.low <= stop
                    hit_target = c.high >= target
                    if hit_stop:
                        # Same-bar ambiguity: count the stop, the worse fill.
                        exit_price, exit_time, reason = stop, c.ts, "stop"
                        break
                    if hit_target:
                        exit_price, exit_time, reason = target, c.ts, "target"
                        break
                else:
                    hit_stop = c.high >= stop
                    hit_target = c.low <= target
                    if hit_stop:
                        exit_price, exit_time, reason = stop, c.ts, "stop"
                        break
                    if hit_target:
                        exit_price, exit_time, reason = target, c.ts, "target"
                        break

        if side == Side.LONG:
            pnl = (exit_price - entry) / entry * 100
        else:
            pnl = (entry - exit_price) / entry * 100

        return TradeResult(
            symbol=signal.symbol,
            side=side,
            entry_time=entry_time,
            entry_price=entry,
            exit_time=exit_time,
            exit_price=exit_price,
            pnl_pct=round(pnl, 4),
            reason=reason,
        )

    @staticmethod
    def export_csv(result: BacktestResult, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "symbol",
                    "side",
                    "entry_time",
                    "entry_price",
                    "exit_time",
                    "exit_price",
                    "pnl_pct",
                    "reason",
                ],
            )
            writer.writeheader()
            for t in result.trades:
                writer.writerow(
                    {
                        "symbol": t.symbol,
                        "side": t.side.value,
                        "entry_time": t.entry_time.isoformat(),
                        "entry_price": t.entry_price,
                        "exit_time": t.exit_time.isoformat(),
                        "exit_price": t.exit_price,
                        "pnl_pct": t.pnl_pct,
                        "reason": t.reason,
                    }
                )
        return path


# Imported by callers that previously referenced floor_to_minute via engine internals.
_ = floor_to_minute
