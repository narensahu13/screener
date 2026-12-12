from __future__ import annotations

from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from app.data.candles import floor_to_minute
from app.models import Candle, Side, Signal
from app.strategies.base import Strategy

IST = ZoneInfo("Asia/Kolkata")

_ENTRY_MODES = {"next_open", "next_close", "signal_close"}


def _as_bool(value: Any, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    if value is None:
        return default
    return bool(value)


class TwoCandleMomentum(Strategy):
    """Two-candle momentum on the 09:15 and 09:16 IST bars.

    LONG  if the first candle closes green (when required), the second close
          is above the first close, and the second volume exceeds the first
          volume times min_volume_ratio.
    SHORT is the mirror: first candle red, second close below the first close,
          and the same volume expansion.

    The signal is known when the second candle closes. Default entry is the
    open of the following minute (09:17).
    """

    name = "two_candle_momentum"
    needs_history = False
    default_params: dict[str, Any] = {
        "first_minute": "09:15",
        "second_minute": "09:16",
        "entry_minute": "09:17",
        "trigger_minute": "09:16",
        "require_green_red": True,
        "min_volume_ratio": 1.0,
        "entry_mode": "next_open",
        "allow_long": True,
        "allow_short": True,
    }

    def on_candle(self, symbol: str, candles: list[Candle]) -> Signal | None:
        if not candles:
            return None

        by_day: dict = {}
        for c in candles:
            ts = floor_to_minute(c.ts).astimezone(IST)
            by_day.setdefault(ts.date(), []).append(c)

        for day in sorted(by_day.keys(), reverse=True):
            signal = self._signal_for_day(symbol, by_day[day])
            if signal is _MISSING:
                continue
            return signal
        return None

    def signal_on_day(
        self,
        symbol: str,
        day_candles: list[Candle],
        history: list[Candle],
    ) -> Signal | None:
        """Evaluate one session. Later bars must not affect the decision."""
        _ = history
        signal = self._signal_for_day(symbol, day_candles)
        if signal is _MISSING:
            return None
        return signal

    def prepare_entry(self, signal: Signal, day_candles: list[Candle]) -> Signal | None:
        """Attach the fill price and time. Return None when the entry bar is missing."""
        mode = str(self.params.get("entry_mode", "next_open"))
        if mode not in _ENTRY_MODES:
            mode = "next_open"
        entry_hm = self._parse_hm(str(self.params.get("entry_minute", "09:17")))
        second_hm = self._parse_hm(str(self.params.get("second_minute", "09:16")))

        entry_bar = self._bar_at(day_candles, entry_hm)
        second_bar = self._bar_at(day_candles, second_hm)
        meta = dict(signal.meta)
        meta["entry_mode"] = mode

        if mode == "signal_close":
            if second_bar is None:
                return None
            price = second_bar.close
            ts = second_bar.ts
            # Position is open after the second close; the second bar's range
            # is already finished, so exits start on the following bars.
            meta["include_entry_bar"] = False
        elif mode == "next_close":
            if entry_bar is None:
                return None
            price = entry_bar.close
            ts = entry_bar.ts
            meta["include_entry_bar"] = False
        else:
            if entry_bar is None:
                return None
            price = entry_bar.open
            ts = entry_bar.ts
            # Filled at the open, so the rest of that minute can hit stop/target.
            meta["include_entry_bar"] = True

        meta["entry_price"] = price
        return signal.model_copy(update={"trigger_price": price, "time": ts, "meta": meta})

    def _signal_for_day(self, symbol: str, day_candles: list[Candle]) -> Signal | None | object:
        first_hm = self._parse_hm(str(self.params["first_minute"]))
        second_hm = self._parse_hm(str(self.params["second_minute"]))
        entry_hm = self._parse_hm(str(self.params.get("entry_minute", "09:17")))
        first = self._bar_at(day_candles, first_hm)
        second = self._bar_at(day_candles, second_hm)
        if first is None or second is None:
            return _MISSING

        require_color = _as_bool(self.params.get("require_green_red", True), True)
        min_ratio = float(self.params.get("min_volume_ratio", 1.0))
        allow_long = _as_bool(self.params.get("allow_long", True), True)
        allow_short = _as_bool(self.params.get("allow_short", True), True)

        volume_ok = second.volume > first.volume * min_ratio
        if not volume_ok:
            return None

        first_green = first.close > first.open
        first_red = first.close < first.open
        side: Side | None = None
        if (
            allow_long
            and second.close > first.close
            and (first_green or not require_color)
        ):
            side = Side.LONG
        elif (
            allow_short
            and second.close < first.close
            and (first_red or not require_color)
        ):
            side = Side.SHORT

        if side is None:
            return None

        vol_ratio = (second.volume / first.volume) if first.volume > 0 else None
        entry_bar = self._bar_at(day_candles, entry_hm)
        mode = str(self.params.get("entry_mode", "next_open"))
        if mode == "next_open" and entry_bar is not None:
            trigger_price = entry_bar.open
        elif mode == "next_close" and entry_bar is not None:
            trigger_price = entry_bar.close
        else:
            trigger_price = second.close

        scan_time = self._entry_clock(second.ts, entry_hm)
        return Signal(
            symbol=symbol,
            side=side,
            strategy=self.name,
            trigger_price=trigger_price,
            range_high=second.close,
            range_low=first.close,
            volume_ratio=round(vol_ratio, 3) if vol_ratio is not None else None,
            time=scan_time,
            meta={
                "first_minute": str(self.params["first_minute"]),
                "second_minute": str(self.params["second_minute"]),
                "entry_minute": str(self.params.get("entry_minute", "09:17")),
                "first_open": first.open,
                "first_close": first.close,
                "first_volume": first.volume,
                "second_open": second.open,
                "second_close": second.close,
                "second_volume": second.volume,
                "min_volume_ratio": min_ratio,
                "require_green_red": require_color,
                "entry_mode": mode,
                "signal_time": second.ts.isoformat(),
            },
        )

    @staticmethod
    def _bar_at(day_candles: list[Candle], hm: time) -> Candle | None:
        for c in day_candles:
            clock = floor_to_minute(c.ts).astimezone(IST).time()
            if clock == hm:
                return c
        return None

    @staticmethod
    def _entry_clock(second_ts: datetime, entry_hm: time) -> datetime:
        ist = floor_to_minute(second_ts).astimezone(IST)
        return ist.replace(hour=entry_hm.hour, minute=entry_hm.minute, second=0, microsecond=0)

    @staticmethod
    def _parse_hm(value: str) -> time:
        h, m = value.split(":")
        return time(int(h), int(m))


_MISSING = object()
