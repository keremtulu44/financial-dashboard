from __future__ import annotations

import pandas as pd

from financial_dashboard.ui.watchlist_view_models import (
    watchlist_domain_status_frame,
    watchlist_summary_frame,
)
from financial_dashboard.watchlist_replay import (
    WatchlistCacheStatus,
    WatchlistReplayStatus,
    WatchlistSymbolSummary,
    WatchlistTargetSummary,
)


def _ready_summary() -> WatchlistSymbolSummary:
    return WatchlistSymbolSummary(
        symbol="THYAO",
        replay_status=WatchlistReplayStatus.READY,
        missing_timeframes=(),
        cache_statuses=(
            WatchlistCacheStatus(timeframe="1d", row_count=160, closed_complete_row_count=160, latest_timestamp="2026-06-09T00:00:00+00:00"),
        ),
        fingerprint=(("1d", 1234, 5678),),
        as_of="2026-06-09T00:00:00+00:00",
        observer_state="DOMAINS_REPORTED",
        mtf_pressure="BULLISH_PRESSURE",
        recovery_evidence="RECOVERY_HOLDING",
        location_state="NO_ESTABLISHED_LOCATION",
        up_structure_stage="UP_ESTABLISHED",
        down_structure_stage="DOWN_DORMANT",
        observer_tensions=(),
        domain_statuses={
            "observer_foundation": "READY",
            "ham_evidence": "READY",
            "targeting": "READY",
        },
        domain_errors={},
        reference_price=106.46,
        reference_timeframe="1h",
        cluster_count=4,
        liquidity_target_count=1,
        technical_zone_count=3,
        nearest_upside=WatchlistTargetSummary(
            side="ABOVE",
            kind="LIQUIDITY_TARGET",
            quality="SUPPORTED",
            distance_percent=3.25,
            distance_atr=1.4,
            liquidity_anchor=109.9,
            independent_origin_count=2,
            raw_source_count=3,
            timeframes=("1d", "1h"),
            roles=("MAGNET",),
        ),
        nearest_downside=None,
        stabil_validity="ACTIVE",
        stabil_dynamics="EXPANDING",
        stabil_distance_percent=4.5,
    )


def _error_summary() -> WatchlistSymbolSummary:
    return WatchlistSymbolSummary(
        symbol="SART",
        replay_status=WatchlistReplayStatus.ERROR,
        replay_error="EngineInputError: No closed and complete candles available for engine input",
        missing_timeframes=("4h", "2h", "1h", "30m"),
        cache_statuses=(),
    )


def test_summary_frame_maps_descriptive_fields_only() -> None:
    frame = watchlist_summary_frame([_ready_summary(), _error_summary()])

    assert list(frame.columns) == [
        "Symbol", "Replay", "Observer state", "MTF pressure", "Recovery", "Location",
        "Reference price", "Nearest upside %", "Nearest downside %",
        "Clusters", "Liquidity targets", "Missing timeframes", "Error",
    ]
    row = frame.iloc[0]
    assert row["Symbol"] == "THYAO"
    assert row["Replay"] == "READY"
    assert row["Observer state"] == "DOMAINS_REPORTED"
    assert row["Reference price"] == 106.46
    assert row["Nearest upside %"] == 3.25
    assert row["Nearest downside %"] is None or pd.isna(row["Nearest downside %"])
    assert row["Clusters"] == 4
    assert row["Liquidity targets"] == 1
    assert row["Missing timeframes"] == "—"
    assert row["Error"] == "—"

    error_row = frame.iloc[1]
    assert error_row["Replay"] == "ERROR"
    assert error_row["Observer state"] == "—"
    assert error_row["Missing timeframes"] == "4h,2h,1h,30m"
    assert "EngineInputError" in error_row["Error"]
    # No derived judgement columns anywhere.
    assert "Action" not in frame.columns
    assert "Recommendation" not in frame.columns
    assert "Signal" not in frame.columns


def test_summary_frame_handles_empty_input() -> None:
    frame = watchlist_summary_frame([])
    assert frame.empty
    assert list(frame.columns) == [
        "Symbol", "Replay", "Observer state", "MTF pressure", "Recovery", "Location",
        "Reference price", "Nearest upside %", "Nearest downside %",
        "Clusters", "Liquidity targets", "Missing timeframes", "Error",
    ]


def test_domain_status_frame_preserves_workspace_domain_order() -> None:
    summary = _ready_summary()
    frame = watchlist_domain_status_frame(summary)

    assert tuple(frame["Domain"]) == (
        "Observer foundation",
        "Ham evidence",
        "Volume Participation",
        "Stabil Support Lifecycle",
        "Volatility / Bands / Fib",
        "Liquidity",
        "Order Block",
        "FVG / Engulfing",
        "Targeting",
        "Semantic Targeting",
    )
    # Domains absent from the summary payload show as unknown, not READY.
    assert frame.iloc[2]["Status"] == "—"
    assert frame.iloc[1]["Status"] == "READY"
    assert frame["Error"].eq("").all()


def test_domain_status_frame_surfaces_errors_as_data() -> None:
    summary = _ready_summary()
    summary.domain_statuses["liquidity"] = "ERROR"
    summary.domain_errors["liquidity"] = "ValueError: pool state missing"

    frame = watchlist_domain_status_frame(summary)
    liquidity_row = frame[frame["Domain"] == "Liquidity"].iloc[0]
    assert liquidity_row["Status"] == "ERROR"
    assert liquidity_row["Error"] == "ValueError: pool state missing"
