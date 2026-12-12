from __future__ import annotations

import abc
from typing import Any

from app.models import Candle, Signal


class Strategy(abc.ABC):
    """Base strategy: inspect candles for a symbol and optionally emit a Signal."""

    name: str = "base"
    default_params: dict[str, Any] = {}
    needs_history: bool = True

    def __init__(self, params: dict[str, Any] | None = None) -> None:
        self.params = {**self.default_params, **(params or {})}

    @abc.abstractmethod
    def on_candle(self, symbol: str, candles: list[Candle]) -> Signal | None:
        """Evaluate latest state. Return a Signal or None."""

    def prepare_entry(self, signal: Signal, day_candles: list[Candle]) -> Signal | None:
        """Optionally set the fill price and time after the signal is known.

        `day_candles` is the full session, including the entry bar. Return None
        to skip the trade. The default fill is the signal trigger price and time.
        """
        return signal

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "params": self.params,
            "defaults": self.default_params,
        }
