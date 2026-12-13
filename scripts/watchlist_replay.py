"""Watchlist batch replay CLI.

Replays the full MarketAnalysisWorkspace for many cached symbols and writes one
descriptive summary row per symbol/run to an append-only JSONL archive. The
summary is descriptive only: it adds no decision authority to the workspace.

Examples:

    python scripts/watchlist_replay.py --cache-root ./data/cache --symbols THYAO,ASELS
    python scripts/watchlist_replay.py --cache-root ./data/cache --watchlist-file watchlist.txt
    python scripts/watchlist_replay.py --cache-root ./data/cache --no-archive --json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from financial_dashboard.analysis_config import ANALYSIS_TIMEFRAMES
from financial_dashboard.watchlist_replay import (
    DEFAULT_ARCHIVE_PATH,
    DEFAULT_CACHE_ROOT,
    discover_watchlist_symbols,
    load_watchlist_file,
    archive_run,
    build_watchlist_summaries,
    summary_payload,
    summary_table_rows,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Descriptive watchlist batch replay (no actions, no predictions)")
    parser.add_argument("--cache-root", default=DEFAULT_CACHE_ROOT, type=Path, help=f"Parquet cache root (default: {DEFAULT_CACHE_ROOT})")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--symbols", default=None, help="Comma-separated symbol list, e.g. THYAO,ASELS")
    source.add_argument("--watchlist-file", default=None, type=Path, help="Text file with one symbol per line (# comments allowed)")
    parser.add_argument("--timeframes", nargs="+", default=list(ANALYSIS_TIMEFRAMES), choices=ANALYSIS_TIMEFRAMES, help="Workspace timeframes to replay")
    parser.add_argument("--profile", default=None, help="Optional Pattern/Compression profile name")
    parser.add_argument("--archive", default=DEFAULT_ARCHIVE_PATH, type=Path, help=f"JSONL archive path (default: {DEFAULT_ARCHIVE_PATH})")
    parser.add_argument("--no-archive", action="store_true", help="Do not append to the archive")
    parser.add_argument("--json", action="store_true", help="Print the full JSON payload per symbol instead of the compact table")
    parser.add_argument("--fail-on-error", action="store_true", help="Exit non-zero if any symbol replay fails")
    return parser.parse_args(argv)


def resolve_symbols(args: argparse.Namespace) -> list[str]:
    if args.symbols:
        return [part.strip() for part in args.symbols.split(",") if part.strip()]
    if args.watchlist_file:
        return load_watchlist_file(args.watchlist_file)
    return discover_watchlist_symbols(args.cache_root)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    symbols = resolve_symbols(args)
    if not symbols:
        print(f"No watchlist symbols resolved for cache root {args.cache_root}", file=sys.stderr)
        return 1

    timeframes = tuple(args.timeframes)
    started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    print(f"Watchlist replay: {len(symbols)} symbol(s), timeframes={' '.join(timeframes)}, cache={args.cache_root}")

    summaries = build_watchlist_summaries(
        args.cache_root,
        symbols,
        timeframes=timeframes,
        pattern_profile=args.profile,
    )

    if args.json:
        for summary in summaries:
            print(json.dumps({"run_started_at": started_at, "summary": summary_payload(summary)}, sort_keys=True, ensure_ascii=False))
    else:
        import pandas as pd

        rows = summary_table_rows(summaries)
        print(pd.DataFrame(rows).to_string(index=False))

    if not args.no_archive:
        archive_path = archive_run(args.archive, summaries, cache_root=args.cache_root, timeframes=timeframes, started_at=started_at)
        print(f"Archive: {archive_path} ({len(summaries)} row(s) appended)")

    failed = [summary.symbol for summary in summaries if not summary.is_ready]
    if failed:
        print(f"Replay failed for: {', '.join(failed)}", file=sys.stderr)
        if args.fail_on_error:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
