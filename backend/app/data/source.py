from __future__ import annotations

import abc
import asyncio
import csv
from datetime import datetime
from pathlib import Path
from typing import AsyncIterator, Callable, Awaitable

from app.config import Settings, get_settings
from app.models import Candle, Tick


class MarketDataSource(abc.ABC):
    """Pluggable market data interface."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._universe: list[dict[str, str]] = []
        self._on_candle: Callable[[Candle], Awaitable[None] | None] | None = None
        self._on_tick: Callable[[Tick], Awaitable[None] | None] | None = None
        self.connected = False
        self.last_candle_time: datetime | None = None

    def load_universe(self, path: Path | None = None) -> list[dict[str, str]]:
        path = path or self.settings.universe_path
        rows: list[dict[str, str]] = []
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                rows.append(
                    {
                        "symbol": row["symbol"].strip(),
                        "instrument_key": row.get("instrument_key", "").strip(),
                        "angel_token": row.get("angel_token", "").strip(),
                        "name": row.get("name", row["symbol"]).strip(),
                        "isin": row.get("isin", "").strip(),
                        "index": row.get("index", "").strip(),
                    }
                )
        self._universe = rows
        return rows

    @property
    def symbols(self) -> list[str]:
        return [r["symbol"] for r in self._universe]

    @property
    def instrument_keys(self) -> list[str]:
        return [r["instrument_key"] for r in self._universe if r.get("instrument_key")]

    def on_candle(self, callback: Callable[[Candle], Awaitable[None] | None]) -> None:
        self._on_candle = callback

    def on_tick(self, callback: Callable[[Tick], Awaitable[None] | None]) -> None:
        self._on_tick = callback

    async def _emit_candle(self, candle: Candle) -> None:
        self.last_candle_time = candle.ts
        if self._on_candle:
            result = self._on_candle(candle)
            if asyncio.iscoroutine(result):
                await result

    async def _emit_tick(self, tick: Tick) -> None:
        if self._on_tick:
            result = self._on_tick(tick)
            if asyncio.iscoroutine(result):
                await result

    @abc.abstractmethod
    async def connect(self) -> None: ...

    @abc.abstractmethod
    async def disconnect(self) -> None: ...

    @abc.abstractmethod
    async def subscribe(self, symbols: list[str] | None = None) -> None: ...

    @abc.abstractmethod
    async def load_history(self, days: int | None = None) -> dict[str, list[Candle]]: ...

    @abc.abstractmethod
    async def get_intraday_candles(self, symbol: str) -> list[Candle]: ...

    @abc.abstractmethod
    async def get_historical_candles(
        self, symbol: str, start: datetime, end: datetime
    ) -> list[Candle]: ...


def _has_angelone_creds(settings: Settings) -> bool:
    return bool(
        settings.angel_api_key
        and settings.angel_client_code
        and settings.angel_password
        and settings.angel_totp_secret
    )


def _has_upstox_creds(settings: Settings) -> bool:
    return bool(settings.upstox_access_token)


def create_data_source(settings: Settings | None = None) -> MarketDataSource:
    """Build the configured source, falling back to mock when live creds are missing."""
    import logging

    settings = settings or get_settings()
    log = logging.getLogger("screener.data")

    if settings.data_source == "angelone":
        if _has_angelone_creds(settings):
            from app.data.angelone import AngelOneSource

            return AngelOneSource(settings)
        log.warning(
            "DATA_SOURCE=angelone but Angel One credentials are incomplete; using mock. "
            "Fill ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PASSWORD, and ANGEL_TOTP_SECRET in .env."
        )

    if settings.data_source == "upstox":
        if _has_upstox_creds(settings):
            from app.data.upstox import UpstoxSource

            return UpstoxSource(settings)
        log.warning(
            "DATA_SOURCE=upstox but UPSTOX_ACCESS_TOKEN is empty; using mock. "
            "Set the Analytics Token in .env when you have one."
        )

    from app.data.mock import MockSource

    return MockSource(settings)
