"""Watchlist incremental cache refresh CLI.

Keeps the local canonical Parquet cache at its right edge for a whole watchlist.
Daily bars refresh from Yahoo Finance; intraday bars require the optional
tvDatafeed `live` extra. Cache-only validation mode never calls a provider.

Examples:

    # Validate cache freshness only (no provider calls):
    python scripts/watchlist_refresh.py --cache-root ./data/cache --cache-only

    # Plan the fetch windows without fetching:
    python scripts/watchlist_refresh.py --cache-root ./data/cache --dry-run

    # Refresh 1d + all intraday timeframes:
    python scripts/watchlist_refresh.py --cache-root ./data/cache --symbols THYAO,ASELS

    # Refresh daily bars only:
    python scripts/watchlist_refresh.py --cache-root ./data/cache --timeframes 1d
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from financial_dashboard.analysis_config import ANALYSIS_TIMEFRAMES
from financial_dashboard.data.parquet_store import ParquetOHLCVStore
from financial_dashboard.watchlist_replay import DEFAULT_CACHE_ROOT, discover_watchlist_symbols, load_watchlist_file
from financial_dashboard.watchlist_refresh import (
    DEFAULT_OVERLAP_BARS,
    FreshnessStatus,
    RefreshStatus,
    ensure_tz_aware,
    prepare_freshness_frame,
    prepare_report_frame,
    refresh_symbol,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Incremental watchlist cache refresh (right-edge merge, never deletes history)")
    parser.add_argument("--cache-root", default=DEFAULT_CACHE_ROOT, type=Path, help=f"Parquet cache root (default: {DEFAULT_CACHE_ROOT})")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--symbols", default=None, help="Comma-separated symbol list, e.g. THYAO,ASELS")
    source.add_argument("--watchlist-file", default=None, type=Path, help="Text file with one symbol per line (# comments allowed)")
    parser.add_argument("--timeframes", nargs="+", default=list(ANALYSIS_TIMEFRAMES), choices=ANALYSIS_TIMEFRAMES, help="Timeframes to refresh/validate")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cache-only", action="store_true", help="Validate freshness only; never call a provider")
    mode.add_argument("--dry-run", action="store_true", help="Report the fetch plan without fetching")
    parser.add_argument("--overlap-bars", type=int, default=DEFAULT_OVERLAP_BARS, help=f"Recent bars re-fetched for revision safety (default: {DEFAULT_OVERLAP_BARS})")
    parser.add_argument("--exchange", default="BIST", help="TradingView exchange for intraday refresh (default: BIST)")
    parser.add_argument("--tv-max-bars", type=int, default=5000, help="tvDatafeed max bars per request (default: 5000)")
    parser.add_argument("--fail-on-stale", action="store_true", help="Exit non-zero if any cache-only validation reports STALE/MISSING")
    return parser.parse_args(argv)


def resolve_symbols(args: argparse.Namespace) -> list[str]:
    if args.symbols:
        return [part.strip() for part in args.symbols.split(",") if part.strip()]
    if args.watchlist_file:
        return load_watchlist_file(args.watchlist_file)
    return discover_watchlist_symbols(args.cache_root)


def build_providers(timeframes: tuple[str, ...], *, exchange: str, tv_max_bars: int) -> tuple[dict[str, object], list[str]]:
    """Daily provider for 1d; tvDatafeed provider for intraday timeframes.

    Returns the provider mapping plus a list of human-readable setup errors for
    timeframes whose provider could not be constructed.
    """

    providers: dict[str, object] = {}
    problems: list[str] = []
    intraday_requested = any(timeframe != "1d" for timeframe in timeframes)

    if "1d" in timeframes:
        try:
            from financial_dashboard.data.yahoo_finance_provider import YahooFinanceDailyProvider

            providers["1d"] = YahooFinanceDailyProvider()
        except Exception as error:  # pragma: no cover - environment dependent
            problems.append(f"1d: Yahoo provider unavailable: {type(error).__name__}: {error}")

    if intraday_requested:
        try:
            from financial_dashboard.data.tvdatafeed_provider import TvDatafeedProvider

            tv_provider = TvDatafeedProvider(exchange=exchange, max_bars=tv_max_bars)
            for timeframe in timeframes:
                if timeframe != "1d":
                    providers[timeframe] = tv_provider
        except Exception as error:  # pragma: no cover - environment dependent
            intraday = " ".join(timeframe for timeframe in timeframes if timeframe != "1d")
            problems.append(
                f"{intraday}: tvDatafeed unavailable; install the live extra with "
                f"`python -m pip install -e \".[live]\"` ({type(error).__name__}: {error})"
            )
    return providers, problems


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    symbols = resolve_symbols(args)
    if not symbols:
        print(f"No watchlist symbols resolved for cache root {args.cache_root}", file=sys.stderr)
        return 1

    timeframes = tuple(args.timeframes)
    now = ensure_tz_aware(datetime.now(timezone.utc))
    store = ParquetOHLCVStore(args.cache_root)

    if args.cache_only:
        any_stale = False
        for symbol in symbols:
            from financial_dashboard.watchlist_refresh import freshness_report

            reports = freshness_report(store, symbol, timeframes, now=now)
            frame = prepare_freshness_frame(reports)
            print(f"\n[{symbol}] cache freshness (now={now.isoformat()})")
            print(frame.to_string(index=False))
            if any(item.status in (FreshnessStatus.STALE, FreshnessStatus.MISSING, FreshnessStatus.EMPTY) for item in reports):
                any_stale = True
        if any_stale:
            print("\nValidation: STALE/MISSING timeframes detected", file=sys.stderr)
            if args.fail_on_stale:
                return 1
        else:
            print("\nValidation: all requested timeframes are FRESH")
        return 0

    providers, problems = build_providers(timeframes, exchange=args.exchange, tv_max_bars=args.tv_max_bars)
    for problem in problems:
        print(f"PROVIDER PROBLEM: {problem}", file=sys.stderr)

    all_reports = []
    for symbol in symbols:
        reports = refresh_symbol(
            store,
            providers,
            symbol,
            timeframes,
            now=now,
            overlap_bars=args.overlap_bars,
            dry_run=args.dry_run,
        )
        all_reports.extend(reports)
        print(f"\n[{symbol}] {'plan' if args.dry_run else 'refresh'}")
        print(prepare_report_frame(reports).to_string(index=False))

    refreshed = sum(1 for report in all_reports if report.status is RefreshStatus.REFRESHED)
    unchanged = sum(1 for report in all_reports if report.status is RefreshStatus.UNCHANGED)
    errors = [report for report in all_reports if report.status is RefreshStatus.ERROR]
    skipped = [report for report in all_reports if report.status is RefreshStatus.SKIPPED]
    print(
        f"\nSummary: {len(symbols)} symbol(s), {len(timeframes)} timeframe(s) | "
        f"refreshed={refreshed} unchanged={unchanged} errors={len(errors)} skipped={len(skipped)}"
    )
    if args.dry_run:
        return 0
    return 1 if errors or skipped else 0


if __name__ == "__main__":
    raise SystemExit(main())
