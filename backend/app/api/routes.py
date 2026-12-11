from __future__ import annotations

import csv
import io
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.backtest.engine import Backtester
from app.backtest.history import load_angelone_history, local_history_available
from app.backtest.loaders import load_candles_path
from app.models import BacktestRequest, BacktestResult, FeedStatus, ScanResult
from app.strategies.registry import get_strategy, list_strategies

IST = ZoneInfo("Asia/Kolkata")
router = APIRouter()


def _app_state(request: Request):
    return request.app.state


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/status", response_model=FeedStatus)
async def status(request: Request) -> FeedStatus:
    scheduler = _app_state(request).scheduler
    return scheduler.status()


@router.get("/strategies")
async def strategies() -> list[dict[str, Any]]:
    return list_strategies()


@router.get("/universe")
async def universe(request: Request) -> list[dict[str, str]]:
    source = _app_state(request).source
    return source._universe


@router.get("/signals")
async def signals(request: Request) -> dict[str, Any]:
    scheduler = _app_state(request).scheduler
    last = scheduler.last_scan
    if last is None:
        return {"signals": [], "scanned_at": None, "strategy": scheduler.strategy_name}
    return last.model_dump(mode="json")


@router.post("/strategy")
async def set_strategy(request: Request, body: dict[str, Any]) -> dict[str, Any]:
    name = body.get("name") or body.get("strategy")
    params = body.get("params") or {}
    if not name:
        raise HTTPException(400, "name is required")
    try:
        get_strategy(name, params)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    scheduler = _app_state(request).scheduler
    scheduler.set_strategy(name, params)
    return {"ok": True, "strategy": name, "params": params}


@router.post("/scan", response_model=ScanResult)
async def scan_now(request: Request) -> ScanResult:
    scheduler = _app_state(request).scheduler
    result = await scheduler.scan_once()
    # also push to websocket listeners
    await scheduler._publish(result)
    return result


def _fixture_path() -> Path:
    return Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "orb_sample.csv"


@router.get("/backtest/sources")
async def backtest_sources(request: Request) -> dict:
    settings = _app_state(request).settings
    local_dir = Path(settings.historical_data_dir)
    creds = bool(
        settings.angel_api_key
        and settings.angel_client_code
        and settings.angel_password
        and settings.angel_totp_secret
    )
    coverage = None
    manifest = local_dir / "manifest.json"
    if manifest.exists():
        import json

        coverage = json.loads(manifest.read_text(encoding="utf-8"))
    return {
        "sources": [
            {
                "id": "local",
                "label": "Local 1-min history",
                "available": local_history_available(local_dir),
                "path": str(local_dir),
                "coverage": coverage,
            },
            {
                "id": "fixture",
                "label": "Sample fixture",
                "available": _fixture_path().exists(),
            },
            {
                "id": "angelone",
                "label": "Angel One historical",
                "available": creds,
                "note": "Uses SmartAPI getCandleData. Requires Angel One credentials.",
            },
        ]
    }


@router.post("/backtest", response_model=BacktestResult)
async def backtest(request: Request, body: BacktestRequest) -> BacktestResult:
    settings = _app_state(request).settings
    fixture = _fixture_path()
    local_dir = Path(body.data_path) if body.data_path else Path(settings.historical_data_dir)
    start = datetime.fromisoformat(body.start_date).replace(tzinfo=IST)
    end = datetime.fromisoformat(body.end_date).replace(hour=23, minute=59, tzinfo=IST)

    bt = Backtester(
        strategy=body.strategy,
        params=body.params,
        exit_mode=body.exit_mode,
        hold_minutes=body.hold_minutes,
        target_pct=body.target_pct,
        stop_pct=body.stop_pct,
    )

    source = body.data_source
    if source == "auto":
        if body.data_path:
            source = "local"
        elif local_history_available(local_dir):
            source = "local"
        elif fixture.exists():
            source = "fixture"
        else:
            source = "local"

    if source == "angelone":
        try:
            data = await load_angelone_history(settings, start, end, body.symbols)
        except RuntimeError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, f"Angel One historical load failed: {exc}") from exc
        if body.symbols:
            data = {s: data[s] for s in body.symbols if s in data}
        return bt.run(data, start=start, end=end)

    if source == "fixture":
        if not fixture.exists():
            raise HTTPException(404, "Fixture data is missing")
        data = load_candles_path(fixture)
        if body.symbols:
            data = {s: data[s] for s in body.symbols if s in data}
        return bt.run(data, start=start, end=end)

    # local seeded history (or an explicit data_path)
    if not local_history_available(local_dir):
        if source == "local" and body.data_source == "local":
            raise HTTPException(
                404,
                f"No local history at {local_dir}. Run scripts/seed_historical.py first.",
            )
        scheduler = _app_state(request).scheduler
        data = dict(scheduler._candles)
        if body.symbols:
            data = {s: data[s] for s in body.symbols if s in data}
        return bt.run(data, start=start, end=end)

    if local_dir.is_dir():
        return bt.run_path(local_dir, start=start, end=end, symbols=body.symbols)

    data = load_candles_path(local_dir)
    if body.symbols:
        data = {s: data[s] for s in body.symbols if s in data}
    return bt.run(data, start=start, end=end)


@router.post("/backtest/export")
async def backtest_export(request: Request, body: BacktestRequest) -> StreamingResponse:
    result = await backtest(request, body)
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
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
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=backtest_trades.csv"},
    )
