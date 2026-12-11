from __future__ import annotations

from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from app.models import Candle

IST = ZoneInfo("Asia/Kolkata")
UTC = ZoneInfo("UTC")

REQUIRED = {"symbol", "ts", "open", "high", "low", "close", "volume"}

# Overnight gaps larger than this are treated as unadjusted split/bonus
# discontinuities (or bad prints) and the session is flagged.
SPLIT_GAP_RATIO = 0.35

SESSION_OPEN = time(9, 15)
SESSION_CLOSE = time(15, 30)


def _as_ist(series: pd.Series) -> pd.Series:
    """Normalize candle timestamps to timezone-aware Asia/Kolkata.

    Hugging Face minute data is stored as UTC instants (09:15 IST == 03:45 UTC).
    Naive values whose clock time falls before the cash open are treated as UTC
    and converted, rather than being labelled IST.
    """
    ts = pd.to_datetime(series, utc=False)
    if getattr(ts.dt, "tz", None) is not None:
        return ts.dt.tz_convert(IST)

    # Mixed offsets can yield object dtype; parse those as UTC-aware then convert.
    if ts.dtype == object:
        ts = pd.to_datetime(series, utc=True)
        return ts.dt.tz_convert(IST)

    hours = ts.dt.hour
    # Regular NSE minutes land in 09:15–15:30 IST. A median hour below 9 on
    # naive stamps is the UTC clock of the same session.
    if len(hours) and float(hours.median()) < 9:
        return ts.dt.tz_localize(UTC).dt.tz_convert(IST)
    return ts.dt.tz_localize(IST)


def _normalize_frame(df: pd.DataFrame, default_symbol: str | None = None) -> pd.DataFrame:
    cols = {c.lower(): c for c in df.columns}
    rename = {}
    aliases = {
        "symbol": ["symbol", "ticker", "tradingsymbol"],
        "ts": ["ts", "timestamp", "datetime", "date", "time"],
        "open": ["open", "o"],
        "high": ["high", "h"],
        "low": ["low", "l"],
        "close": ["close", "c", "ltp"],
        "volume": ["volume", "vol", "v"],
    }
    for target, names in aliases.items():
        for n in names:
            if n in cols:
                rename[cols[n]] = target
                break
    df = df.rename(columns=rename)
    if "symbol" not in df.columns:
        if default_symbol is None:
            raise ValueError("Candle data missing symbol column")
        df["symbol"] = default_symbol
    missing = REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {missing}")
    df = df.copy()
    df["ts"] = _as_ist(df["ts"])
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0).clip(lower=0)
    for col in ("open", "high", "low", "close"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close", "ts"])
    df = df[(df["open"] > 0) & (df["high"] > 0) & (df["low"] > 0) & (df["close"] > 0)]
    minutes = df["ts"].dt.hour * 60 + df["ts"].dt.minute
    df = df[(minutes >= 9 * 60 + 15) & (minutes <= 15 * 60 + 30)]
    df = df.sort_values(["symbol", "ts"]).drop_duplicates(["symbol", "ts"], keep="last")
    return df


def frame_to_candles(df: pd.DataFrame) -> dict[str, list[Candle]]:
    out: dict[str, list[Candle]] = {}
    for symbol, group in df.groupby("symbol", sort=False):
        candles = [
            Candle(
                symbol=str(symbol),
                ts=row.ts.to_pydatetime(),
                open=float(row.open),
                high=float(row.high),
                low=float(row.low),
                close=float(row.close),
                volume=float(row.volume),
            )
            for row in group.itertuples(index=False)
        ]
        candles.sort(key=lambda c: c.ts)
        out[str(symbol)] = candles
    return out


def load_candles_csv(path: Path, symbol: str | None = None) -> dict[str, list[Candle]]:
    df = pd.read_csv(path)
    df = _normalize_frame(df, default_symbol=symbol or path.stem)
    return frame_to_candles(df)


def load_candles_parquet(path: Path, symbol: str | None = None) -> dict[str, list[Candle]]:
    df = pd.read_parquet(path)
    df = _normalize_frame(df, default_symbol=symbol or path.stem)
    return frame_to_candles(df)


def _looks_like_candles(path: Path) -> bool:
    """Skip trade exports and other non-candle files in a history directory."""
    name = path.name.lower()
    if name.startswith("trades") or name.startswith("summary") or name == "manifest.json":
        return False
    if "results" in path.parts:
        return False
    return path.suffix.lower() in {".csv", ".parquet", ".pq"}


def load_candles_path(path: Path) -> dict[str, list[Candle]]:
    path = Path(path)
    if path.is_dir():
        merged: dict[str, list[Candle]] = {}
        for child in sorted(path.glob("**/*")):
            if not child.is_file() or not _looks_like_candles(child):
                continue
            if child.suffix.lower() == ".csv":
                part = load_candles_csv(child)
            elif child.suffix.lower() in {".parquet", ".pq"}:
                part = load_candles_parquet(child)
            else:
                continue
            for sym, candles in part.items():
                merged.setdefault(sym, []).extend(candles)
        for sym in merged:
            merged[sym].sort(key=lambda c: c.ts)
        return merged
    if path.suffix.lower() == ".csv":
        return load_candles_csv(path)
    if path.suffix.lower() in {".parquet", ".pq"}:
        return load_candles_parquet(path)
    raise ValueError(f"Unsupported data path: {path}")


def iter_symbol_frames(path: Path):
    """Yield (symbol, normalized frame) without holding the full universe."""
    path = Path(path)
    files: list[Path]
    if path.is_dir():
        files = [
            child
            for child in sorted(path.glob("**/*"))
            if child.is_file() and _looks_like_candles(child)
        ]
    else:
        files = [path]

    # Seeded history is one symbol per file. Yield as files are read so a
    # full-universe load does not keep every candle frame in memory.
    pending: dict[str, list[pd.DataFrame]] = {}
    multi_symbol = False
    for child in files:
        if child.suffix.lower() == ".csv":
            df = pd.read_csv(child)
        else:
            df = pd.read_parquet(child)
        df = _normalize_frame(df, default_symbol=child.stem)
        symbols = df["symbol"].astype(str).unique()
        if len(symbols) == 1 and not multi_symbol and not pending:
            yield str(symbols[0]), df.sort_values("ts").drop_duplicates(["symbol", "ts"], keep="last")
            continue
        multi_symbol = True
        for symbol, group in df.groupby("symbol", sort=False):
            pending.setdefault(str(symbol), []).append(group)

    for symbol in sorted(pending):
        frame = pd.concat(pending[symbol], ignore_index=True)
        frame = frame.sort_values("ts").drop_duplicates(["symbol", "ts"], keep="last")
        yield symbol, frame


def filter_date_range(
    data: dict[str, list[Candle]], start: datetime, end: datetime
) -> dict[str, list[Candle]]:
    out: dict[str, list[Candle]] = {}
    for sym, candles in data.items():
        filtered = [c for c in candles if start <= c.ts <= end]
        if filtered:
            out[sym] = filtered
    return out


def flagged_split_sessions(candles: list[Candle], gap_ratio: float = SPLIT_GAP_RATIO) -> set:
    """Sessions whose open gaps sharply versus the prior session close.

    Unadjusted split/bonus prints show up as ~50% (or larger) overnight gaps.
    Those sessions are flagged so the backtester can skip them.
    """
    flagged: set = set()
    prev_close: float | None = None
    prev_day = None
    session_open: float | None = None
    session_day = None

    def _close_session() -> None:
        nonlocal prev_close, prev_day
        if session_day is not None and session_open is not None and prev_close and prev_close > 0:
            gap = abs(session_open - prev_close) / prev_close
            if gap >= gap_ratio:
                flagged.add(session_day)

    last_close: float | None = None
    for c in candles:
        day = c.ts.astimezone(IST).date() if c.ts.tzinfo else c.ts.date()
        if session_day is None:
            session_day = day
            session_open = c.open
        elif day != session_day:
            _close_session()
            prev_close = last_close
            prev_day = session_day
            session_day = day
            session_open = c.open
        last_close = c.close
    _close_session()
    _ = prev_day
    return flagged
