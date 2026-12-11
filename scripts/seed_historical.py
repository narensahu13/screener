"""Seed local 1-min NSE history from the Hugging Face minute dataset.

Downloads only the universe symbols and a recent window, converts UTC
timestamps to IST, and writes one Parquet file per symbol under
data/historical/ (git-ignored).

Usage (from repo root):

    python scripts/seed_historical.py
    python scripts/seed_historical.py --start 2025-11-01 --end 2026-11-14
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE = ROOT / "data" / "universe.csv"
OUT_DIR = ROOT / "data" / "historical"
HF_BASE = "hf://datasets/xxparthparekhxx/indian-stock-market-minute-data"
SHARDS = [f"{HF_BASE}/minute/train-{i:05d}.parquet" for i in range(10)]

# Universe ticker -> dataset ticker when the listing was renamed.
SYMBOL_ALIASES = {
    "GMRINFRA": "GMRAIRPORT",
    "HBLPOWER": "HBLENGINE",
    "KALPATPOWR": "KPIL",
    "NMDCSTEEL": "NSLNISP",
    "TATAMOTORS": "TMPV",
    "ZOMATO": "ETERNAL",
    "NATURALGAS": "GSPL",
}


def load_universe(path: Path) -> list[str]:
    with open(path, newline="", encoding="utf-8") as f:
        return [row["symbol"].strip() for row in csv.DictReader(f) if row.get("symbol")]


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed NSE 1-min history from Hugging Face")
    parser.add_argument("--start", default="", help="YYYY-MM-DD (IST). Default: ~12 months before --end")
    parser.add_argument("--end", default="2026-11-14", help="YYYY-MM-DD (IST, inclusive)")
    parser.add_argument("--universe", default=str(UNIVERSE))
    parser.add_argument("--out", default=str(OUT_DIR))
    args = parser.parse_args()

    end = datetime.fromisoformat(args.end).date()
    if args.start:
        start = datetime.fromisoformat(args.start).date()
    else:
        start = end - timedelta(days=370)

    universe = load_universe(Path(args.universe))
    universe_set = set(universe)
    # dataset symbol -> stored universe symbol.
    # Prefer an exact dataset match. Use a rename alias only when that
    # dataset ticker is not itself a universe symbol.
    wanted: dict[str, str] = {sym: sym for sym in universe}
    for sym in universe:
        alias = SYMBOL_ALIASES.get(sym)
        if alias and alias not in universe_set:
            wanted[alias] = sym

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute("SET threads TO 4")

    symbols_sql = ", ".join("'" + s.replace("'", "''") + "'" for s in sorted(wanted))
    # Inclusive IST calendar window, compared as UTC instants.
    start_utc = f"{start.isoformat()} 00:00:00+05:30"
    end_utc = f"{(end + timedelta(days=1)).isoformat()} 00:00:00+05:30"

    import pandas as pd

    written_symbols: set[str] = set()
    written = 0
    rows = 0
    saw_rows = False

    def _prepare(df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        df["symbol"] = df["symbol"].map(lambda s: wanted.get(str(s), str(s)))
        df["ts"] = pd.to_datetime(df["timestamp"], utc=True).dt.tz_convert("Asia/Kolkata")
        df = df.drop(columns=["timestamp"])
        minutes = df["ts"].dt.hour * 60 + df["ts"].dt.minute
        df = df[(minutes >= 9 * 60 + 15) & (minutes <= 15 * 60 + 30)]
        df = df[(df["open"] > 0) & (df["high"] > 0) & (df["low"] > 0) & (df["close"] > 0)]
        df["volume"] = df["volume"].clip(lower=0)
        df = df.drop_duplicates(["symbol", "ts"], keep="last")
        return df.sort_values(["symbol", "ts"])

    # Write one shard at a time so the full extract is never held in memory.
    for shard in SHARDS:
        df = con.sql(
            f"""
            SELECT symbol, timestamp, open, high, low, close, volume
            FROM '{shard}'
            WHERE symbol IN ({symbols_sql})
              AND timestamp >= TIMESTAMPTZ '{start_utc}'
              AND timestamp < TIMESTAMPTZ '{end_utc}'
            """
        ).df()
        print(f"{shard.rsplit('/', 1)[-1]}: {len(df)} rows", flush=True)
        if df.empty:
            continue
        saw_rows = True
        raw = _prepare(df)
        for symbol, group in raw.groupby("symbol", sort=True):
            path = out / f"{symbol}.parquet"
            group = group[["symbol", "ts", "open", "high", "low", "close", "volume"]].copy()
            for col in ("open", "high", "low", "close", "volume"):
                group[col] = group[col].astype("float64")
            if path.exists() and symbol in written_symbols:
                prev = pd.read_parquet(path)
                group = pd.concat([prev, group], ignore_index=True)
                group = group.drop_duplicates(["symbol", "ts"], keep="last").sort_values("ts")
            group.to_parquet(path, index=False)
            if symbol not in written_symbols:
                written_symbols.add(str(symbol))
                written += 1
            rows += len(group)

    if not saw_rows:
        raise SystemExit("No rows returned from the Hugging Face dataset")

    # Row counts above add rewritten totals; recount from files for the manifest.
    rows = 0
    for symbol in written_symbols:
        rows += len(pd.read_parquet(out / f"{symbol}.parquet", columns=["ts"]))

    missing = sorted(set(universe) - written_symbols)
    manifest = {
        "source": "xxparthparekhxx/indian-stock-market-minute-data",
        "start": start.isoformat(),
        "end": end.isoformat(),
        "symbols_requested": len(universe),
        "symbols_written": written,
        "rows": rows,
        "missing_symbols": missing,
        "timezone": "Asia/Kolkata",
        "note": "Timestamps converted from dataset UTC to IST. Prices are split/bonus adjusted by the dataset publisher.",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
