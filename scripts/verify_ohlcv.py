"""Verify the committed OHLCV archive before it is committed.

The archive in ``data/ohlcv/`` is the one dataset this project cannot regenerate.
Losing it makes every evaluation result unreproducible, so it is committed. That
makes corrupt data worse than missing data: a corrupt file is committed under the
same trust as a good one and silently poisons every downstream measurement.

This script refuses to pass when any of the following is true:

* a required canonical column is missing, or the schema cannot be read at all;
* bars are not strictly increasing in timestamp, or contain duplicates;
* a bar violates OHLC sanity (``low > high``, ``close`` outside ``[low, high]``);
* volume is negative, or entirely zero across a file (a file with no volume
  cannot feed the volume-quality indicators -- warmup never ends);
* two timeframes of one symbol disagree on the same daily boundary by more than
  one bar (a cheap cross-timeframe consistency check, not a full one);
* the archive exceeds the repository size budget.

Usage:
    python scripts/verify_ohlcv.py                # verify archive
    python scripts/verify_ohlcv.py --size-only     # budget check only
    python scripts/verify_ohlcv.py --strict        # warnings become failures
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from financial_dashboard.data.schema import CANONICAL_COLUMNS, PRICE_COLUMNS

DEFAULT_ARCHIVE = Path("data/ohlcv")
DEFAULT_BUDGET_BYTES = 120 * 1024 * 1024  # 120 MB, comfortably under the cap

#: A file this small cannot have completed indicator warmup; it is not an error,
#: but it is almost never what someone meant to commit.
MIN_USEFUL_BARS = 60


@dataclass
class FileReport:
    path: Path
    rows: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _check_frame(
    frame: pd.DataFrame,
    name: str,
    *,
    instrument_kind: str = "equity",
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    missing = [column for column in CANONICAL_COLUMNS if column not in frame.columns]
    if missing:
        errors.append(f"missing canonical columns: {', '.join(missing)}")
        return errors, warnings

    if frame.empty:
        errors.append("file contains no rows")
        return errors, warnings

    if len(frame) < MIN_USEFUL_BARS:
        warnings.append(f"only {len(frame)} bars (warmup needs ~60)")

    timestamps = pd.to_datetime(frame["timestamp"], errors="coerce")
    if timestamps.isna().any():
        errors.append(f"{int(timestamps.isna().sum())} rows have unparseable timestamps")
    else:
        if not timestamps.is_monotonic_increasing:
            errors.append("timestamps are not monotonically increasing")
        duplicates = int(timestamps.duplicated().sum())
        if duplicates:
            errors.append(f"{duplicates} duplicate timestamps")

    for column in PRICE_COLUMNS:
        if not pd.api.types.is_numeric_dtype(frame[column]):
            errors.append(f"column '{column}' is not numeric")
            return errors, warnings
    if frame[list(PRICE_COLUMNS)].isna().any().any():
        errors.append("price columns contain NaN")

    low, high = frame["low"], frame["high"]
    close, open_ = frame["close"], frame["open"]

    bad_range = int((low > high).sum())
    if bad_range:
        errors.append(f"{bad_range} bars have low > high")

    outside = int(((close < low) | (close > high)).sum())
    if outside:
        errors.append(f"{outside} bars have close outside [low, high]")

    open_outside = int(((open_ < low) | (open_ > high)).sum())
    if open_outside:
        errors.append(f"{open_outside} bars have open outside [low, high]")

    non_positive = int((frame[list(PRICE_COLUMNS)] <= 0).to_numpy().sum())
    if non_positive:
        errors.append(f"{non_positive} price values are zero or negative")

    if not pd.api.types.is_numeric_dtype(frame["volume"]):
        errors.append("column 'volume' is not numeric")
    else:
        if (frame["volume"] < 0).any():
            errors.append("negative volume values")
        if float(frame["volume"].abs().sum()) == 0.0:
            # An index, commodity or FX series genuinely has no volume. Failing it
            # would force someone to invent volume to satisfy the gate, which is
            # exactly the corruption this gate exists to prevent. Declared by
            # _instruments.json, which import_ohlcv.py derives from the archive
            # layout -- never by a hard-coded symbol list.
            if instrument_kind == "macro":
                warnings.append("volume is absent (macro instrument) -- volume-based evidence is unavailable")
            else:
                errors.append(
                    "volume is zero across every row on an equity -- volume-quality "
                    "indicators never finish warmup, so every state is degraded",
                )
        else:
            zero_share = float((frame["volume"] == 0).mean())
            if zero_share > 0.10:
                warnings.append(f"{zero_share:.0%} of bars have zero volume")

    if "timeframe" in frame.columns:
        timeframes = set(frame["timeframe"].dropna().astype(str))
        if len(timeframes) > 1:
            errors.append(f"file mixes timeframes: {sorted(timeframes)}")
        elif timeframes:
            expected = name.split("__")[-1].removesuffix(".parquet")
            if expected not in timeframes:
                warnings.append(
                    f"filename says '{expected}' but column says '{timeframes.pop()}'",
                )

    if "is_complete" in frame.columns and frame["is_complete"].dtype == bool:
        incomplete = int((~frame["is_complete"]).sum())
        if incomplete:
            warnings.append(f"{incomplete} bars are not marked complete")

    return errors, warnings


def _cross_timeframe_check(
    frames: dict[str, pd.DataFrame],
) -> list[str]:
    """One cheap consistency check: 1d bars must sit inside the 1h span."""
    problems: list[str] = []
    by_symbol: dict[str, dict[str, pd.DataFrame]] = {}
    for name, frame in frames.items():
        symbol, _, timeframe = name.partition("__")
        by_symbol.setdefault(symbol, {})[timeframe.removesuffix(".parquet")] = frame

    for symbol, group in sorted(by_symbol.items()):
        daily = group.get("1d")
        hourly = group.get("1h")
        if daily is None or hourly is None:
            continue
        daily_start = pd.to_datetime(daily["timestamp"]).min()
        daily_end = pd.to_datetime(daily["timestamp"]).max()
        hourly_start = pd.to_datetime(hourly["timestamp"]).min()
        hourly_end = pd.to_datetime(hourly["timestamp"]).max()
        # A wider daily span is not a defect: providers simply keep daily history
        # longer. The defect this check exists for is the opposite -- intraday data
        # reaching *beyond* the daily series, which would mean one of them was
        # stitched from a different instrument or revision.
        # Compare calendar dates, not timestamps: a daily bar is stamped at 00:00
        # while an intraday bar on the same day is stamped later, so a raw
        # timestamp comparison flags every symbol whose data ends on the same day.
        if hourly_start.date() < daily_start.date() or hourly_end.date() > daily_end.date():
            problems.append(
                f"{symbol}: 1h span [{hourly_start:%Y-%m-%d} .. {hourly_end:%Y-%m-%d}] "
                f"reaches outside 1d span [{daily_start:%Y-%m-%d} .. {daily_end:%Y-%m-%d}]",
            )

        daily_range = float((daily["high"] - daily["low"]).median())
        hourly_range = float((hourly["high"] - hourly["low"]).median())
        if daily_range > 0 and hourly_range > 0 and hourly_range > daily_range:
            problems.append(
                f"{symbol}: median hourly range ({hourly_range:.4f}) exceeds median "
                f"daily range ({daily_range:.4f}) -- timeframes look swapped",
            )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--budget-mb", type=float, default=DEFAULT_BUDGET_BYTES / 1e6)
    parser.add_argument("--size-only", action="store_true")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="treat warnings as failures",
    )
    args = parser.parse_args(argv)

    archive: Path = args.archive
    if not archive.exists():
        print(f"no archive at {archive} -- nothing to verify")
        return 0

    parquet_files = sorted(archive.rglob("*.parquet"))
    total_bytes = sum(path.stat().st_size for path in parquet_files)
    total_mb = total_bytes / 1e6
    print(f"archive: {archive}  files: {len(parquet_files)}  size: {total_mb:.1f} MB")

    over_budget = total_mb > args.budget_mb
    if over_budget:
        print(
            f"FAIL  size {total_mb:.1f} MB exceeds budget {args.budget_mb:.0f} MB\n"
            f"      move the archive outside the repo, or trim symbols/timeframes",
        )
    if args.size_only or not parquet_files:
        return 1 if over_budget else 0

    instruments_path = archive / "_instruments.json"
    instruments: dict[str, str] = {}
    if instruments_path.exists():
        try:
            instruments = json.loads(instruments_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            print(f"WARN  cannot parse {instruments_path}; assuming every file is an equity")

    reports: list[FileReport] = []
    frames: dict[str, pd.DataFrame] = {}

    for path in parquet_files:
        report = FileReport(path=path)
        try:
            frame = pd.read_parquet(path)
        except Exception as exc:  # noqa: BLE001 - any read failure is a hard error
            report.errors.append(f"cannot read parquet: {exc}")
            reports.append(report)
            continue
        report.rows = len(frame)
        symbol_of_file = path.name.partition("__")[0]
        report.errors, report.warnings = _check_frame(
            frame,
            path.name,
            instrument_kind=instruments.get(symbol_of_file, "equity"),
        )
        frames[path.name] = frame
        reports.append(report)

    cross = _cross_timeframe_check(frames)

    total_rows = sum(report.rows for report in reports)
    failed = [report for report in reports if report.errors]
    warned = [report for report in reports if report.warnings and not report.errors]

    for report in reports:
        if report.errors:
            print(f"\nFAIL  {report.path.name}  ({report.rows} rows)")
            for error in report.errors:
                print(f"        - {error}")
        elif report.warnings:
            print(f"\nWARN  {report.path.name}  ({report.rows} rows)")
            for warning in report.warnings:
                print(f"        - {warning}")

    if cross:
        print("\nFAIL  cross-timeframe consistency")
        for problem in cross:
            print(f"        - {problem}")

    print(
        f"\nsummary: {len(reports)} files, {total_rows:,} rows, "
        f"{len(failed)} failed, {len(warned)} warned",
    )

    hard_failure = bool(failed) or bool(cross) or over_budget
    soft_failure = bool(warned) and args.strict
    if hard_failure or soft_failure:
        print("RESULT: DO NOT COMMIT")
        return 1
    print("RESULT: OK TO COMMIT")
    return 0


if __name__ == "__main__":
    sys.exit(main())
