"""Target visitation measurement CLI.

Runs the causal targeting historical replay for one cached symbol, then measures
how price behaved after each descriptive target cluster became available.
Output is strictly retrospective measurement: no prediction, advice or action.

Examples:

    python scripts/target_visitation.py --cache-root ./data/cache --symbol THYAO
    python scripts/target_visitation.py --cache-root ./data/cache --symbol THYAO \
        --reference-timeframe 1h --step 2 --max-points 40 --horizon-bars 30
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from financial_dashboard.data.parquet_store import ParquetOHLCVStore
from financial_dashboard.targeting_historical_replay import TargetingHistoricalReplayRunner
from financial_dashboard.targeting_visitation import (
    DEFAULT_HORIZON_BARS,
    VisitationMeasureNote,
    build_visitation_ledger,
    ledger_frame,
    summarize_visitation,
    summary_frame,
)
from financial_dashboard.analysis_config import ANALYSIS_TIMEFRAMES
from financial_dashboard.data.analysis_inputs import load_analysis_inputs


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Descriptive target visitation measurement (retrospective, no advice)")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--cache-root", required=True, type=Path)
    parser.add_argument("--timeframes", nargs="+", default=list(ANALYSIS_TIMEFRAMES), choices=ANALYSIS_TIMEFRAMES)
    parser.add_argument("--reference-timeframe", default="1h", choices=ANALYSIS_TIMEFRAMES)
    parser.add_argument("--minimum-bars-per-timeframe", type=int, default=20)
    parser.add_argument("--step", type=int, default=1, help="Reference-bar stride between replay points (default: 1)")
    parser.add_argument("--max-points", type=int, default=None, help="Keep only the last N replay points")
    parser.add_argument("--horizon-bars", type=int, default=DEFAULT_HORIZON_BARS, help=f"Future bars examined per point (default: {DEFAULT_HORIZON_BARS})")
    parser.add_argument("--archive", default="storage/target_visitation/archive.jsonl", type=Path, help="JSONL archive path")
    parser.add_argument("--no-archive", action="store_true")
    parser.add_argument("--json", action="store_true", help="Print rows as JSON instead of tables")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    store = ParquetOHLCVStore(args.cache_root)

    replay = TargetingHistoricalReplayRunner(store).replay(
        args.symbol,
        timeframes=tuple(args.timeframes),
        reference_timeframe=args.reference_timeframe,
        minimum_bars_per_timeframe=args.minimum_bars_per_timeframe,
        step=args.step,
        max_points=args.max_points,
    )
    if not replay.points:
        print("No replay points: not enough causally available bars.", file=sys.stderr)
        return 1

    reference_frame = load_analysis_inputs(store, symbol=args.symbol, timeframes=tuple(args.timeframes)).for_timeframe(
        args.reference_timeframe
    ).input_batch.frame

    ledger = build_visitation_ledger(
        replay,
        reference_frame,
        reference_timeframe=args.reference_timeframe,
        horizon_bars=args.horizon_bars,
    )
    summaries = summarize_visitation(ledger)

    if args.json:
        payload = {
            "measures": [note.value for note in VisitationMeasureNote],
            "symbol": replay.symbol,
            "reference_timeframe": replay.reference_timeframe,
            "points": len(replay.points),
            "rows": [
                {
                    "available_at": str(row.available_at),
                    "cluster": row.cluster_identity,
                    "side": row.side,
                    "kind": row.kind,
                    "quality": row.quality,
                    "envelope_low": row.envelope_low,
                    "envelope_high": row.envelope_high,
                    "anchor_price": row.anchor_price,
                    "distance_atr": row.distance_atr,
                    "touched": row.touched,
                    "bars_to_touch": row.bars_to_touch,
                    "anchor_reached": row.anchor_reached,
                    "passed_through": row.passed_through,
                    "horizon_bars_used": row.horizon_bars_used,
                    "measurable": row.measurable,
                }
                for row in ledger
            ],
            "summaries": [
                {
                    "cluster": item.cluster_identity,
                    "side": item.side,
                    "kind": item.kind,
                    "quality": item.quality,
                    "occurrences": item.occurrences,
                    "touched_count": item.touched_count,
                    "touch_rate": item.touch_rate,
                    "anchor_reached_count": item.anchor_reached_count,
                    "passed_through_count": item.passed_through_count,
                    "median_bars_to_touch": item.median_bars_to_touch,
                    "median_distance_atr": item.median_distance_atr,
                }
                for item in summaries
            ],
        }
        print(json.dumps(payload, sort_keys=True, ensure_ascii=False))
    else:
        print(f"Target visitation: {replay.symbol} | points={len(replay.points)} | horizon={args.horizon_bars} bars | measures={[note.value for note in VisitationMeasureNote]}")
        print("\nOccurrence ledger (first 50 rows):")
        print(ledger_frame(ledger).head(50).to_string(index=False))
        print("\nPer-cluster summary:")
        print(summary_frame(summaries).to_string(index=False) if summaries else "(no measurable cluster occurrences)")

    if not args.no_archive:
        args.archive.parent.mkdir(parents=True, exist_ok=True)
        run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        line = {
            "schema_version": 1,
            "run_id": run_id,
            "symbol": replay.symbol,
            "reference_timeframe": replay.reference_timeframe,
            "points": len(replay.points),
            "horizon_bars": args.horizon_bars,
            "measures": [note.value for note in VisitationMeasureNote],
            "summaries": [
                {
                    "cluster": item.cluster_identity,
                    "side": item.side,
                    "kind": item.kind,
                    "quality": item.quality,
                    "occurrences": item.occurrences,
                    "touched_count": item.touched_count,
                    "touch_rate": item.touch_rate,
                    "anchor_reached_count": item.anchor_reached_count,
                    "passed_through_count": item.passed_through_count,
                    "median_bars_to_touch": item.median_bars_to_touch,
                    "median_distance_atr": item.median_distance_atr,
                }
                for item in summaries
            ],
        }
        with args.archive.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n")
        print(f"\nArchive: {args.archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
