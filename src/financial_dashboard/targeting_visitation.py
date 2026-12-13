"""Descriptive target visitation measurement.

Given a ``TargetingHistoricalReplay`` (causal prefixes only) and the prepared
reference-timeframe frame, this module measures what price did *after* each
descriptive target cluster became available:

- ``touch``: a future reference bar's [low, high] range intersected the
  cluster envelope within the measurement horizon;
- ``anchor reached``: the cluster's Liquidity anchor price was touched;
- ``passed through``: price moved beyond the cluster envelope after touching.

Everything is a retrospective measurement of already replayed, causally
available clusters. No prediction, probability, advice or action is produced.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from statistics import median
from typing import Any

import pandas as pd

from financial_dashboard.analysis_config import CLOSE_LABELLED_TIMEFRAMES
from financial_dashboard.targeting.models import TargetCluster
from financial_dashboard.targeting_historical_replay import (
    TargetingHistoricalReplay,
    TargetingReplayPoint,
)

DEFAULT_HORIZON_BARS = 20


@dataclass(frozen=True, slots=True)
class ClusterVisitationRow:
    available_at: Any
    cluster_identity: str
    side: str
    kind: str
    quality: str
    envelope_low: float
    envelope_high: float
    anchor_price: float | None
    distance_atr: float
    independent_origin_count: int
    touched: bool
    bars_to_touch: int | None
    anchor_reached: bool
    passed_through: bool
    horizon_bars_used: int
    measurable: bool


@dataclass(frozen=True, slots=True)
class ClusterVisitationSummary:
    cluster_identity: str
    side: str
    kind: str
    quality: str
    occurrences: int
    touched_count: int
    touch_rate: float
    anchor_reached_count: int
    passed_through_count: int
    median_bars_to_touch: float | None
    median_distance_atr: float


def _cluster_rows(cluster: TargetCluster) -> dict[str, Any]:
    return {
        "cluster_identity": cluster.identity,
        "side": cluster.side.value,
        "kind": cluster.kind.value,
        "quality": cluster.quality.value,
        "envelope_low": float(cluster.envelope_low),
        "envelope_high": float(cluster.envelope_high),
        "anchor_price": None if cluster.liquidity_anchor is None else float(cluster.liquidity_anchor),
        "distance_atr": float(cluster.distance_atr),
        "independent_origin_count": int(cluster.independent_origin_count),
    }


def build_visitation_ledger(
    replay: TargetingHistoricalReplay,
    reference_frame: pd.DataFrame,
    *,
    reference_timeframe: str,
    horizon_bars: int = DEFAULT_HORIZON_BARS,
) -> tuple[ClusterVisitationRow, ...]:
    """Measure post-availability price behaviour for every replayed cluster.

    ``reference_frame`` is the prepared closed+complete reference-timeframe frame
    the replay itself used. Future bars respect the bar-label contract:

    - intraday left-labelled bars: the first future bar is the one whose label
      equals ``available_at`` (that bar's price action happens after it);
    - close-labelled bars (``1d``): the labelled bar's session ended at its
      label, so it is excluded and measurement starts at the next label.

    At most ``horizon_bars`` future bars are examined. Points without any
    future bar (right edge) stay in the ledger but are marked not measurable.
    """

    if horizon_bars < 1:
        raise ValueError("horizon_bars must be >= 1")

    normalized_reference = reference_timeframe.strip().lower()
    close_labelled = normalized_reference in CLOSE_LABELLED_TIMEFRAMES
    search_side = "right" if close_labelled else "left"

    timestamps = pd.to_datetime(reference_frame["timestamp"], errors="raise")
    ordered = reference_frame.assign(_ts=timestamps).sort_values("_ts", kind="stable")
    ts_series = ordered["_ts"].reset_index(drop=True)

    lows = ordered["low"].to_numpy(dtype=float)
    highs = ordered["high"].to_numpy(dtype=float)

    rows: list[ClusterVisitationRow] = []
    for point in replay.points:
        outcome_rows = _point_rows(
            point,
            ts_series,
            lows,
            highs,
            horizon_bars,
            search_side=search_side,
        )
        rows.extend(outcome_rows)
    return tuple(rows)


def _point_rows(
    point: TargetingReplayPoint,
    ts_series: pd.Series,
    lows: Any,
    highs: Any,
    horizon_bars: int,
    *,
    search_side: str,
) -> list[ClusterVisitationRow]:
    snapshot = point.snapshot
    available_at = pd.Timestamp(point.available_at)

    # First strictly-future reference bar relative to causal availability.
    start = int(ts_series.searchsorted(available_at, side=search_side))
    future_highs = highs[start : start + horizon_bars]
    future_lows = lows[start : start + horizon_bars]
    horizon_used = int(len(future_highs))

    outcome_rows: list[ClusterVisitationRow] = []
    for cluster in snapshot.clusters:
        base = _cluster_rows(cluster)
        touched = False
        bars_to_touch: int | None = None
        anchor_reached = False
        passed_through = False

        anchor = base["anchor_price"]
        for offset in range(horizon_used):
            bar_low = float(future_lows[offset])
            bar_high = float(future_highs[offset])
            if not touched and bar_low <= base["envelope_high"] and bar_high >= base["envelope_low"]:
                touched = True
                bars_to_touch = offset + 1  # 1-based count of future bars until touch
            if anchor is not None:
                if base["side"] == "ABOVE" and bar_high >= anchor:
                    anchor_reached = True
                if base["side"] == "BELOW" and bar_low <= anchor:
                    anchor_reached = True
            if base["side"] == "ABOVE" and bar_high > base["envelope_high"]:
                passed_through = True
            if base["side"] == "BELOW" and bar_low < base["envelope_low"]:
                passed_through = True

        outcome_rows.append(ClusterVisitationRow(
            available_at=point.available_at,
            horizon_bars_used=horizon_used,
            touched=touched,
            bars_to_touch=bars_to_touch,
            anchor_reached=anchor_reached,
            passed_through=passed_through,
            measurable=horizon_used > 0,
            **base,
        ))
    return outcome_rows


def summarize_visitation(rows: tuple[ClusterVisitationRow, ...] | list[ClusterVisitationRow]) -> tuple[ClusterVisitationSummary, ...]:
    """Aggregate occurrence rows per cluster identity; all proportions are descriptive."""

    grouped: dict[tuple[str, str, str, str], list[ClusterVisitationRow]] = {}
    order: list[tuple[str, str, str, str]] = []
    for row in rows:
        if not row.measurable:
            continue  # right-edge rows without future bars cannot be measured
        key = (row.cluster_identity, row.side, row.kind, row.quality)
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(row)

    summaries: list[ClusterVisitationSummary] = []
    for key in order:
        items = grouped[key]
        identity, side, kind, quality = key
        touched = [item for item in items if item.touched]
        bars_to_touch = [item.bars_to_touch for item in touched if item.bars_to_touch is not None]
        summaries.append(ClusterVisitationSummary(
            cluster_identity=identity,
            side=side,
            kind=kind,
            quality=quality,
            occurrences=len(items),
            touched_count=len(touched),
            touch_rate=len(touched) / len(items) if items else 0.0,
            anchor_reached_count=sum(1 for item in items if item.anchor_reached),
            passed_through_count=sum(1 for item in items if item.passed_through),
            median_bars_to_touch=None if not bars_to_touch else float(median(bars_to_touch)),
            median_distance_atr=float(median([item.distance_atr for item in items])),
        ))
    return tuple(summaries)


def ledger_frame(rows: tuple[ClusterVisitationRow, ...] | list[ClusterVisitationRow]) -> "pd.DataFrame":
    data = [
        {
            "Available at": str(row.available_at),
            "Cluster": row.cluster_identity,
            "Side": row.side,
            "Kind": row.kind,
            "Quality": row.quality,
            "Env low": round(row.envelope_low, 4),
            "Env high": round(row.envelope_high, 4),
            "Anchor": row.anchor_price,
            "Dist ATR": round(row.distance_atr, 3),
            "Touched": "YES" if row.touched else "NO",
            "Bars to touch": row.bars_to_touch,
            "Anchor hit": "YES" if row.anchor_reached else "NO",
            "Passed": "YES" if row.passed_through else "NO",
            "Horizon": row.horizon_bars_used,
            "Measurable": "YES" if row.measurable else "NO",
        }
        for row in rows
    ]
    return pd.DataFrame(data, columns=(
        "Available at", "Cluster", "Side", "Kind", "Quality", "Env low", "Env high",
        "Anchor", "Dist ATR", "Touched", "Bars to touch", "Anchor hit", "Passed", "Horizon", "Measurable",
    ))


def summary_frame(summaries: tuple[ClusterVisitationSummary, ...] | list[ClusterVisitationSummary]) -> "pd.DataFrame":
    data = [
        {
            "Cluster": item.cluster_identity,
            "Side": item.side,
            "Kind": item.kind,
            "Quality": item.quality,
            "Occurrences": item.occurrences,
            "Touched": item.touched_count,
            "Touch rate": round(item.touch_rate, 3),
            "Anchor hit": item.anchor_reached_count,
            "Passed": item.passed_through_count,
            "Median bars to touch": item.median_bars_to_touch,
            "Median dist ATR": round(item.median_distance_atr, 3),
        }
        for item in summaries
    ]
    return pd.DataFrame(data, columns=(
        "Cluster", "Side", "Kind", "Quality", "Occurrences", "Touched", "Touch rate",
        "Anchor hit", "Passed", "Median bars to touch", "Median dist ATR",
    ))


class VisitationMeasureNote(StrEnum):
    """Fixed narration facts so archived output cannot drift into advice."""

    DESCRIPTIVE_ONLY = "DESCRIPTIVE_ONLY"
    CAUSAL_FUTURE_BARS_ONLY = "CAUSAL_FUTURE_BARS_ONLY"
    NO_PREDICTION = "NO_PREDICTION"


__all__ = [
    "DEFAULT_HORIZON_BARS",
    "ClusterVisitationRow",
    "ClusterVisitationSummary",
    "VisitationMeasureNote",
    "build_visitation_ledger",
    "ledger_frame",
    "summarize_visitation",
    "summary_frame",
]
