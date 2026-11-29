"""Convert the archived raw OHLCV sources into the canonical parquet store.

Two trees, two jobs:

* ``data/raw/``    -- provider-shaped files exactly as they arrived (csv.gz/json).
                      Archived so an upstream revision can always be re-derived.
* ``data/ohlcv/``  -- canonical parquet, the only form engines read.

The conversion is deliberately dumb: it renames the timestamp column, hands the
frame to the existing ``ParquetOHLCVStore.merge_and_save`` (the single write path),
and records what it did. It does not resample, re-grid, re-timezone or repair.

Why no re-grid: the intraday bars are stamped at bar *start* on a 09:30 grid
(09:30, 10:30, ... for 1h; 09:30, 11:30, ... for 2h), while the BIST continuous
session opens at 10:00. Shifting them onto a 10:00 grid would invent timestamps
that never existed in the source and would change bar boundaries for the native
2h/4h series. The alignment question is left to the consumer; this script's only
job is to carry the data across without altering a single value.

Usage:
    python scripts/import_ohlcv.py                # convert everything
    python scripts/import_ohlcv.py --dry-run      # report without writing
    python scripts/import_ohlcv.py --timeframes 1d,1h
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from financial_dashboard.data.parquet_store import ParquetOHLCVStore

RAW_ROOT = Path("data/raw")
STORE_ROOT = Path("data/ohlcv")
TIMESTAMP_ALIASES = ("bar_time", "timestamp", "time", "datetime", "date")


@dataclass
class ImportReport:
    converted: int = 0
    skipped: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    rows: int = 0
    per_timeframe: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {
            "converted": self.converted,
            "rows": self.rows,
            "per_timeframe": dict(sorted(self.per_timeframe.items())),
            "skipped": self.skipped,
            "failed": self.failed,
        }


def _read_source(path: Path) -> pd.DataFrame:
    if path.suffix == ".gz" and path.name.endswith(".csv.gz"):
        frame = pd.read_csv(path)
    elif path.suffix == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        frame = pd.DataFrame(payload if isinstance(payload, list) else payload.get("bars", []))
    else:
        raise ValueError(f"unsupported source file: {path.name}")

    rename = {alias: "timestamp" for alias in TIMESTAMP_ALIASES if alias in frame.columns}
    if "timestamp" not in frame.columns and rename:
        frame = frame.rename(columns=rename)
    if "timestamp" not in frame.columns:
        raise ValueError(f"no timestamp column in {path.name}: {list(frame.columns)}")
    return frame


def _iter_sources(raw_root: Path, timeframes: set[str] | None) -> list[tuple[str, str, Path]]:
    """Yield ``(symbol, timeframe, path)`` for every backfill pair."""
    found: list[tuple[str, str, Path]] = []
    backfill = raw_root / "backfill"
    if not backfill.exists():
        return found
    for path in sorted(backfill.glob("*.csv.gz")):
        stem = path.name.removesuffix(".csv.gz")
        symbol, _, timeframe = stem.rpartition("_")
        if not symbol or not timeframe:
            continue
        if timeframes is not None and timeframe not in timeframes:
            continue
        found.append((symbol, timeframe, path))
    return found


def _instrument_kinds(raw_root: Path) -> dict[str, str]:
    """Classify instruments from the archive layout, not from a hard-coded list.

    ``data/raw/macro/`` holds indices, commodities and FX; ``data/raw/backfill/``
    holds single equities. A symbol that appears in both is recorded as macro:
    indices legitimately carry no volume, and correcting that would be inventing
    data. This mapping is derived from evidence on disk, and is written next to
    the parquet so the verifier never has to guess.
    """
    kinds: dict[str, str] = {}
    macro = raw_root / "macro"
    if macro.exists():
        for path in macro.glob("*.csv.gz"):
            symbol = path.name.split("_")[0]
            kinds[symbol] = "macro"
    backfill = raw_root / "backfill"
    if backfill.exists():
        for path in backfill.glob("*.csv.gz"):
            symbol = path.name.removesuffix(".csv.gz").rpartition("_")[0]
            kinds.setdefault(symbol, "equity")
    return kinds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path, default=RAW_ROOT)
    parser.add_argument("--store-root", type=Path, default=STORE_ROOT)
    parser.add_argument("--timeframes", default=None, help="comma separated, e.g. 1d,1h")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report", type=Path, default=None, help="write JSON report here")
    args = parser.parse_args(argv)

    timeframes = (
        {part.strip() for part in args.timeframes.split(",") if part.strip()}
        if args.timeframes
        else None
    )

    sources = _iter_sources(args.raw_root, timeframes)
    if not sources:
        print(f"no source files under {args.raw_root / 'backfill'}")
        return 0

    store = ParquetOHLCVStore(args.store_root)
    report = ImportReport()

    for symbol, timeframe, path in sources:
        label = f"{symbol}:{timeframe}"
        try:
            frame = _read_source(path)
        except Exception as exc:  # noqa: BLE001 - report, never abort the batch
            report.failed[label] = f"read: {exc}"
            continue
        try:
            if args.dry_run:
                preview = frame.copy()
                preview["timestamp"] = pd.to_datetime(preview["timestamp"], errors="raise")
                rows = len(preview)
            else:
                # The single write path: canonicalize + dedupe + sort + parquet.
                merged = store.merge_and_save(
                    frame,
                    symbol=symbol,
                    timeframe=timeframe,
                    source="backfill",
                )
                rows = len(merged)
        except Exception as exc:  # noqa: BLE001
            report.failed[label] = f"convert: {exc}"
            continue
        report.converted += 1
        report.rows += rows
        report.per_timeframe[timeframe] = report.per_timeframe.get(timeframe, 0) + 1

    print(f"sources: {len(sources)}  converted: {report.converted}  failed: {len(report.failed)}")
    for timeframe, count in sorted(report.per_timeframe.items()):
        print(f"  {timeframe:>4}: {count} files")
    print(f"  rows written: {report.rows:,}")
    if report.failed:
        print("\nfailures:")
        for label, reason in list(report.failed.items())[:20]:
            print(f"  {label}: {reason}")
    if args.dry_run:
        print("\n(dry run: nothing was written)")

    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report.as_dict(), indent=2), encoding="utf-8")
        print(f"report: {args.report}")

    if not args.dry_run:
        kinds = _instrument_kinds(args.raw_root)
        manifest = args.store_root / "_instruments.json"
        manifest.write_text(json.dumps(kinds, indent=2, sort_keys=True), encoding="utf-8")
        macro = sum(1 for kind in kinds.values() if kind == "macro")
        print(f"instruments: {len(kinds)} ({macro} macro, {len(kinds) - macro} equity) -> {manifest}")

    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
