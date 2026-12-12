from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from app.backtest.loaders import _normalize_frame, flagged_split_sessions, load_candles_csv, load_candles_parquet
from app.models import Candle

IST = ZoneInfo("Asia/Kolkata")
FIXTURE = Path(__file__).parent / "fixtures" / "orb_sample.csv"


def test_fixture_timestamps_stay_ist():
    data = load_candles_csv(FIXTURE)
    first = data["RELIANCE"][0]
    assert first.ts.tzinfo is not None
    assert first.ts.astimezone(IST).hour == 9
    assert first.ts.astimezone(IST).minute == 15


def test_utc_aware_timestamps_convert_to_ist(tmp_path: Path):
    frame = pd.DataFrame(
        {
            "symbol": ["RELIANCE", "RELIANCE"],
            "timestamp": [
                datetime(2026, 11, 13, 3, 45, tzinfo=ZoneInfo("UTC")),
                datetime(2026, 11, 13, 3, 46, tzinfo=ZoneInfo("UTC")),
            ],
            "open": [100.0, 101.0],
            "high": [101.0, 102.0],
            "low": [99.0, 100.0],
            "close": [100.5, 101.5],
            "volume": [10, 12],
        }
    )
    path = tmp_path / "utc.parquet"
    frame.to_parquet(path, index=False)
    data = load_candles_parquet(path)
    bars = data["RELIANCE"]
    assert bars[0].ts.astimezone(IST).strftime("%H:%M") == "09:15"
    assert bars[1].ts.astimezone(IST).strftime("%H:%M") == "09:16"


def test_naive_utc_clock_is_not_labelled_ist():
    frame = pd.DataFrame(
        {
            "symbol": ["INFY", "INFY", "INFY"],
            "timestamp": [
                "2026-11-13 03:45:00",
                "2026-11-13 03:46:00",
                "2026-11-13 06:30:00",
            ],
            "open": [10.0, 10.1, 10.2],
            "high": [10.2, 10.3, 10.4],
            "low": [9.9, 10.0, 10.1],
            "close": [10.1, 10.2, 10.3],
            "volume": [1, 2, 3],
        }
    )
    out = _normalize_frame(frame)
    hours = [ts.tz_convert(IST).hour for ts in out["ts"]]
    minutes = [ts.tz_convert(IST).minute for ts in out["ts"]]
    assert hours[0] == 9 and minutes[0] == 15
    assert hours[1] == 9 and minutes[1] == 16


def test_negative_volume_is_clipped():
    frame = pd.DataFrame(
        {
            "symbol": ["AAA"],
            "ts": ["2026-11-13 09:15:00"],
            "open": [10.0],
            "high": [10.0],
            "low": [10.0],
            "close": [10.0],
            "volume": [-5],
        }
    )
    out = _normalize_frame(frame)
    assert float(out.iloc[0]["volume"]) == 0.0


def test_split_gap_session_is_flagged():
    candles = [
        Candle(symbol="X", ts=datetime(2026, 6, 1, 9, 15, tzinfo=IST), open=100, high=101, low=99, close=100, volume=1),
        Candle(symbol="X", ts=datetime(2026, 6, 1, 15, 29, tzinfo=IST), open=100, high=101, low=99, close=100, volume=1),
        Candle(symbol="X", ts=datetime(2026, 6, 2, 9, 15, tzinfo=IST), open=50, high=51, low=49, close=50, volume=1),
        Candle(symbol="X", ts=datetime(2026, 6, 3, 9, 15, tzinfo=IST), open=50.5, high=51, low=50, close=50.2, volume=1),
    ]
    flagged = flagged_split_sessions(candles)
    assert datetime(2026, 6, 2).date() in flagged
    assert datetime(2026, 6, 3).date() not in flagged
