from __future__ import annotations

import pandas as pd
import pytest

from financial_dashboard.targeting.models import (
    TargetCluster,
    TargetClusterKind,
    TargetClusterQuality,
    TargetEvidence,
    TargetEvidenceFamily,
    TargetEvidenceType,
    TargetRole,
    TargetSide,
    TargetingSnapshot,
)
from financial_dashboard.targeting_historical_replay import (
    TargetingHistoricalReplay,
    TargetingReplayPoint,
)
from financial_dashboard.targeting_visitation import (
    ClusterVisitationRow,
    build_visitation_ledger,
    ledger_frame,
    summarize_visitation,
    summary_frame,
)

ZONE_LOW = 100.0
ZONE_HIGH = 101.0


def _evidence(available_at: str, side_above: bool) -> TargetEvidence:
    return TargetEvidence(
        uid="ev-1",
        symbol="TEST",
        timeframe="1h",
        evidence_type=TargetEvidenceType.LIQUIDITY,
        family=TargetEvidenceFamily.STRUCTURAL,
        roles=(TargetRole.MAGNET,),
        low=ZONE_LOW,
        high=ZONE_HIGH,
        anchor_price=101.0,
        origin_index=3,
        origin_time=pd.Timestamp(available_at) - pd.Timedelta(hours=2),
        confirmed_at=pd.Timestamp(available_at) - pd.Timedelta(hours=1),
        available_at=pd.Timestamp(available_at),
        source_state="ACTIVE",
        target_eligible=True,
        native_origin_id="pool-1",
        origin_event_id="event-1",
        source_identity="THYAO:1h:pool-1",
    )


def _cluster(*, identity: str, side: TargetSide, anchor: float | None, available_at: str) -> TargetCluster:
    return TargetCluster(
        identity=identity,
        side=side,
        kind=TargetClusterKind.LIQUIDITY_TARGET,
        envelope_low=ZONE_LOW,
        envelope_high=ZONE_HIGH,
        core_low=None,
        core_high=None,
        liquidity_anchor=anchor,
        distance_price=5.0,
        distance_percent=5.0,
        distance_atr=1.2,
        evidence=(_evidence(available_at, side is TargetSide.ABOVE),),
        raw_source_count=1,
        independent_origin_count=1,
        independent_family_count=1,
        timeframes_present=("1h",),
        roles_present=(TargetRole.MAGNET,),
        quality=TargetClusterQuality.SINGLE,
    )


def _snapshot(clusters: tuple[TargetCluster, ...], price: float, as_of: str) -> TargetingSnapshot:
    return TargetingSnapshot(
        symbol="TEST",
        as_of=pd.Timestamp(as_of),
        current_price=price,
        reference_timeframe="1h",
        reference_atr=1.0,
        clusters=clusters,
        nearest_upside_target=None,
        nearest_downside_target=None,
        highest_confluence_upside=None,
        highest_confluence_downside=None,
    )


def _reference_frame() -> pd.DataFrame:
    """1h bars around the zone. t2..t8 are strictly after available_at."""
    times = [f"2026-01-02T0{hour}:00:00+02:00" for hour in range(0, 9)]
    rows = []
    closes = [99.0, 100.5, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0, 108.0]
    for index, (time, close) in enumerate(zip(times, closes)):
        rows.append({
            "timestamp": pd.Timestamp(time),
            "open": close - 0.5,
            "high": close + 0.5,   # t2 high = 102.5 crosses the 100-101 envelope upward
            "low": close - 0.8,
            "close": close,
            "volume": 1000.0,
        })
    return pd.DataFrame(rows)


def _replay_with_snapshot(as_of: str, price: float) -> TargetingHistoricalReplay:
    cluster = _cluster(identity="clu-1", side=TargetSide.ABOVE, anchor=101.0, available_at=as_of)
    point = TargetingReplayPoint(
        reference_index=1,
        reference_timestamp=pd.Timestamp(as_of) - pd.Timedelta(hours=1),
        available_at=pd.Timestamp(as_of),
        snapshot=_snapshot((cluster,), price, as_of),
    )
    return TargetingHistoricalReplay(
        symbol="TEST",
        timeframes=("1h",),
        reference_timeframe="1h",
        points=(point,),
        transitions=(),
    )


def test_upside_cluster_touch_anchor_and_pass_through() -> None:
    as_of = "2026-01-02T01:00:00+02:00"  # left-labelled intraday: bar t1 starts at available_at
    replay = _replay_with_snapshot(as_of, 99.5)
    frame = _reference_frame()

    ledger = build_visitation_ledger(replay, frame, reference_timeframe="1h", horizon_bars=5)
    assert len(ledger) == 1
    row = ledger[0]

    assert row.measurable is True
    assert row.horizon_bars_used == 5
    # Bar starting exactly at available_at is the first measured future bar.
    assert row.touched is True
    assert row.bars_to_touch == 1
    assert row.anchor_reached is True  # t1 high = 101.0 >= anchor 101.0
    assert row.passed_through is True  # t1 high = 101.0 == envelope_high? no: t2 high 102.5 crosses


def test_no_future_bars_marks_row_not_measurable() -> None:
    # available_at equals the close time of the last cached bar: the next bar has
    # not closed yet, so there is no causally measurable future bar.
    as_of = "2026-01-02T09:00:00+02:00"
    replay = _replay_with_snapshot(as_of, 107.5)
    frame = _reference_frame()

    ledger = build_visitation_ledger(replay, frame, reference_timeframe="1h", horizon_bars=5)
    assert len(ledger) == 1
    row = ledger[0]
    assert row.measurable is False
    assert row.horizon_bars_used == 0
    assert row.touched is False
    assert row.bars_to_touch is None
    # Not-measurable rows never enter the summary denominator.
    assert summarize_visitation(ledger) == ()


def test_summary_touch_rate_and_median_bars(tmp_path) -> None:
    rows = [
        ClusterVisitationRow(
            available_at=pd.Timestamp("2026-01-02T01:00:00+02:00"),
            cluster_identity="clu-1",
            side="ABOVE",
            kind="LIQUIDITY_TARGET",
            quality="SINGLE",
            envelope_low=ZONE_LOW,
            envelope_high=ZONE_HIGH,
            anchor_price=101.0,
            distance_atr=1.2,
            independent_origin_count=1,
            touched=True,
            bars_to_touch=2,
            anchor_reached=True,
            passed_through=True,
            horizon_bars_used=5,
            measurable=True,
        ),
        ClusterVisitationRow(
            available_at=pd.Timestamp("2026-01-02T03:00:00+02:00"),
            cluster_identity="clu-1",
            side="ABOVE",
            kind="LIQUIDITY_TARGET",
            quality="SINGLE",
            envelope_low=ZONE_LOW,
            envelope_high=ZONE_HIGH,
            anchor_price=101.0,
            distance_atr=0.8,
            independent_origin_count=1,
            touched=False,
            bars_to_touch=None,
            anchor_reached=False,
            passed_through=False,
            horizon_bars_used=5,
            measurable=True,
        ),
    ]
    summaries = summarize_visitation(rows)
    assert len(summaries) == 1
    item = summaries[0]
    assert item.occurrences == 2
    assert item.touched_count == 1
    assert item.touch_rate == 0.5
    assert item.anchor_reached_count == 1
    assert item.passed_through_count == 1
    assert item.median_bars_to_touch == 2.0
    assert item.median_distance_atr == 1.0
    assert summary_frame(summaries) is not None


def test_horizon_must_be_positive() -> None:
    replay = _replay_with_snapshot("2026-01-02T01:00:00+02:00", 99.5)
    with pytest.raises(ValueError, match="horizon_bars"):
        build_visitation_ledger(replay, _reference_frame(), reference_timeframe="1h", horizon_bars=0)


def test_ledger_frame_is_wellformed() -> None:
    replay = _replay_with_snapshot("2026-01-02T01:00:00+02:00", 99.5)
    ledger = build_visitation_ledger(replay, _reference_frame(), reference_timeframe="1h", horizon_bars=5)
    frame = ledger_frame(ledger)
    assert list(frame.columns)[0] == "Available at"
    assert list(frame.columns)[-1] == "Measurable"
    assert len(frame) == len(ledger)


def test_real_workspace_replay_without_clusters_yields_empty_ledger(tmp_path) -> None:
    """Contract: the smooth synthetic cache produces no target clusters, so the
    measurement stays empty and must not invent rows."""

    from financial_dashboard.data.parquet_store import ParquetOHLCVStore
    from _ui_test_data import make_ui_store
    from financial_dashboard.data.analysis_inputs import load_analysis_inputs
    from financial_dashboard.targeting_historical_replay import TargetingHistoricalReplayRunner

    make_ui_store(tmp_path)
    store = ParquetOHLCVStore(tmp_path)
    replay = TargetingHistoricalReplayRunner(store).replay("THYAO", timeframes=("1h",), reference_timeframe="1h", step=8)
    assert len(replay.points) > 0
    frame = load_analysis_inputs(store, symbol="THYAO", timeframes=("1h",)).for_timeframe("1h").input_batch.frame
    ledger = build_visitation_ledger(replay, frame, reference_timeframe="1h", horizon_bars=10)
    assert ledger == ()
    assert summarize_visitation(ledger) == ()
