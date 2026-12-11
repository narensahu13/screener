"""Historical candle loaders used by the backtest API.

Local files under data/historical are the seeded research path.
Angel One getCandleData remains available when SmartAPI credentials exist.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from app.config import Settings
from app.data.angelone import AngelOneSource
from app.models import Candle


def local_history_available(path: Path) -> bool:
    if not path.exists():
        return False
    if path.is_file():
        return path.suffix.lower() in {".csv", ".parquet", ".pq"}
    for child in path.glob("**/*"):
        if child.is_file() and child.suffix.lower() in {".csv", ".parquet", ".pq"}:
            return True
    return False


async def load_angelone_history(
    settings: Settings,
    start: datetime,
    end: datetime,
    symbols: list[str] | None = None,
) -> dict[str, list[Candle]]:
    """Fetch ONE_MINUTE candles through the Angel One historical API.

    Requires ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PASSWORD and ANGEL_TOTP_SECRET.
    """
    source = AngelOneSource(settings)
    source._require_creds()
    await source.connect()
    try:
        wanted = symbols or source.symbols
        out: dict[str, list[Candle]] = {}
        for sym in wanted:
            if sym not in source._symbol_to_token:
                continue
            out[sym] = await source.get_historical_candles(sym, start, end)
        return out
    finally:
        await source.disconnect()
