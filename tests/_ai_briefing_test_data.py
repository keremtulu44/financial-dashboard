"""AI brifing testleri için sahte workspace verisi."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any


def make_fake_workspace(symbol: str = "THYAO") -> Any:
    pressure = SimpleNamespace(
        state="BULLISH_PRESSURE",
        anchor_direction="UP",
        lower_timeframe_direction="UP",
        change="STABLE",
        recovery_status="NONE",
        reasons=["üst zaman dilimi baskısı güçlü", "alt zaman dilimi uyumlu"],
    )
    prog_up = SimpleNamespace(
        stage="H4_BOS",
        rank=8,
        timeframe="4h",
        event_uid="evt-1",
        event_type="BOS",
        bos_maturity="CONTINUATION",
        directly_confirmed_timeframes=("4h",),
    )
    prog_down = SimpleNamespace(
        stage="NONE",
        rank=0,
        timeframe=None,
        event_uid=None,
        event_type=None,
        bos_maturity="NOT_APPLICABLE",
        directly_confirmed_timeframes=(),
    )
    event = SimpleNamespace(
        event_uid="evt-1",
        timeframe="4h",
        scope="EXTERNAL",
        event_type="BOS",
        direction="UP",
        confirmed_at="2026-12-10T17:45:00",
        broken_level=230.0,
        origin_price=220.0,
        quality=0.82,
        bos_maturity="CONTINUATION",
        confirmation_status="CONFIRMED",
        relevance="ACTIVE",
    )
    structure = SimpleNamespace(
        upward=prog_up,
        downward=prog_down,
        latest_external_events=(event,),
        latest_internal_events=(),
        as_of="2026-12-10T17:45:00",
    )
    zone = SimpleNamespace(
        zone_uid="zone-1",
        side="SUPPORT",
        kind="RANGE_BOUNDARY",
        lifecycle="ACTIVE",
        timeframe="1d",
        low=225.0,
        high=228.5,
        center=226.75,
        touches=3,
        quality=0.7,
    )
    conflict = SimpleNamespace(
        conflict_uid="conf-1",
        kind="OVERLAP",
        support_timeframe="1d",
        resistance_timeframe="4h",
        overlap_low=225.0,
        overlap_high=228.5,
        gap_atr=0.1,
    )
    location = SimpleNamespace(
        state="ESTABLISHED_ZONES",
        established_zones=(zone,),
        opposing_conflicts=(conflict,),
        confluence=(),
        linked_event_count=2,
        no_match_event_count=0,
    )
    observation = SimpleNamespace(
        state="DOMAINS_REPORTED",
        tensions=(),
        facts=["üç alan raporlandı"],
    )
    observer = SimpleNamespace(
        pressure=pressure,
        structure=structure,
        location=location,
        observation=observation,
    )

    def family(balance: float, activity: float) -> Any:
        return SimpleNamespace(balance=balance, activity=activity, coverage=100.0, ready=True, confidence=1.0)

    ham_latest = SimpleNamespace(
        timestamp="2026-12-10T18:00:00",
        data_quality="OK",
        raw=SimpleNamespace(
            atr=5.2,
            atr_ratio=1.1,
            price_context=0.6,
            net_evidence_score=2.5,
            valid_evidence_count=8,
            up_evidence_count=5,
            down_evidence_count=2,
            volume_trust=0.8,
        ),
        families=SimpleNamespace(
            price=family(12.0, 55.0),
            momentum=family(8.0, 60.0),
            timing=family(4.0, 45.0),
            flow=family(6.0, 50.0),
        ),
    )
    ham_result = SimpleNamespace(
        timeframes=("1d",),
        timeframe_replays=(SimpleNamespace(timeframe="1d", latest=ham_latest),),
    )

    volume_metrics = SimpleNamespace(
        rvol=1.8,
        volume_z_score=1.2,
        volume_level="HIGH",
        capital_level="MEDIUM",
        net_progress_atr=1.5,
        directional_efficiency=0.6,
        effort_result_class="POSITIVE",
    )
    volume_latest = SimpleNamespace(
        timestamp="2026-12-10T18:00:00",
        status="READY",
        data_quality="READY",
        state="STRUCTURE_SUPPORTED",
        evidence_direction=1,
        metrics=volume_metrics,
    )
    volume_link = SimpleNamespace(
        event_type="BOS",
        relation="STRUCTURE_SUPPORTED",
        confirmed_at="2026-12-10T17:45:00",
        broken_level=230.0,
    )
    volume_result = SimpleNamespace(
        timeframes=("1d",),
        timeframe_replays=(
            SimpleNamespace(timeframe="1d", latest=volume_latest, event_links=(volume_link,)),
        ),
    )

    stabil_snapshot = SimpleNamespace(
        as_of="2026-12-10T18:00:00",
        support_level=225.0,
        support_floor=220.0,
        validity="ACTIVE",
        dynamics="EXPANDING",
        progression="REBASED_HIGHER",
        distance_pct=3.3,
        distance_atr=1.4,
        bars_above_support=5,
        bars_below_support=0,
        reclaim_count=1,
        close_below_support=False,
        close_below_floor=False,
    )
    stabil_support_result = SimpleNamespace(timeframe="1d", snapshot=stabil_snapshot)

    volatility_export = SimpleNamespace(
        direction=0.8,
        direction_bias=1,
        quality=0.7,
        regime=2,
        band_state=1,
        fib_state=1,
        structure_state=1,
        coherence=1,
        active_swing_direction=1,
        active_swing_start=220.0,
        active_swing_end=232.5,
        break_reference_level=230.0,
    )
    volatility_snapshot = SimpleNamespace(
        timestamp="2026-12-10T17:00:00",
        confirmed_export=volatility_export,
        early=SimpleNamespace(state="NONE", evidence_count=0, displacement_atr=1.2),
    )
    volatility_result = SimpleNamespace(
        by_timeframe={"1h": SimpleNamespace(snapshots=(volatility_snapshot,))}
    )

    def target_item(uid: str, low: float, high: float, anchor: float, family_name: str) -> Any:
        return SimpleNamespace(
            uid=uid,
            timeframe="1d",
            evidence_type=f"{family_name}_POOL",
            family=family_name,
            roles=("SUPPLY",),
            low=low,
            high=high,
            anchor_price=anchor,
            source_state="ACTIVE",
            target_eligible=True,
            confirmed_at="2026-12-09T18:00:00",
        )

    liquidity_result = SimpleNamespace(evidence=(target_item("liq-1", 240.0, 242.0, 241.0, "LIQUIDITY"),))
    order_block_result = SimpleNamespace(evidence=(target_item("ob-1", 228.0, 230.0, 229.0, "ORDER_BLOCK"),))
    fvg_engulfing_result = SimpleNamespace(evidence=(target_item("fvg-1", 226.0, 228.0, 227.0, "FVG"),))

    cluster = SimpleNamespace(
        identity="cluster-1",
        side="UPSIDE",
        kind="LIQUIDITY_TARGET",
        quality="HIGH",
        envelope_low=239.0,
        envelope_high=242.0,
        core_low=240.0,
        core_high=241.0,
        liquidity_anchor=241.0,
        distance_price=7.5,
        distance_percent=3.2,
        distance_atr=1.44,
        independent_origin_count=3,
        raw_source_count=5,
        timeframes_present=("1d", "4h"),
        roles_present=("SUPPLY",),
    )
    targeting_result = SimpleNamespace(
        current_price=232.5,
        reference_timeframe="1h",
        reference_atr=5.2,
        as_of="2026-12-10T17:00:00",
        clusters=(cluster,),
        nearest_upside_target=SimpleNamespace(identity="cluster-1"),
        nearest_downside_target=None,
        highest_confluence_upside=SimpleNamespace(identity="cluster-1"),
        highest_confluence_downside=None,
        nearest_internal_upside_liquidity=SimpleNamespace(
            uid="liq-1", timeframe="1d", low=240.0, high=242.0, anchor_price=241.0
        ),
        nearest_internal_downside_liquidity=None,
        nearest_external_upside_liquidity=None,
        nearest_external_downside_liquidity=None,
    )

    semantic_targeting_result = SimpleNamespace(
        current_price=232.5,
        reference_atr=5.2,
        as_of="2026-12-10T17:00:00",
        objectives=(
            SimpleNamespace(
                identity="obj-1",
                kind="MAGNET",
                side="UPSIDE",
                behavior="ATTRACT",
                low=240.0,
                high=242.0,
                anchor_price=241.0,
                roles=("MAGNET",),
            ),
        ),
        reaction_zones=(
            SimpleNamespace(
                identity="rz-1",
                kind="REACTION",
                side="DOWNSIDE",
                behavior="REPEL",
                low=225.0,
                high=228.0,
                anchor_price=226.0,
                roles=("DEMAND",),
            ),
        ),
        confirmations=(),
        nearest_upside_objective=SimpleNamespace(identity="obj-1"),
        nearest_downside_objective=None,
        upside_arrival=SimpleNamespace(state="APPROACHING", conflicts=()),
        downside_arrival=None,
    )

    ready = SimpleNamespace(status="READY")

    return SimpleNamespace(
        symbol=symbol,
        timeframes=("1d", "4h", "2h", "1h", "30m"),
        fingerprint=((f"{symbol}__1d.parquet", 12, 34),),
        observer=observer,
        ham=ready,
        volume=ready,
        stabil_support=ready,
        volatility=ready,
        liquidity=ready,
        order_block=ready,
        fvg_engulfing=ready,
        targeting=ready,
        semantic_targeting=ready,
        ham_result=ham_result,
        volume_result=volume_result,
        stabil_support_result=stabil_support_result,
        volatility_result=volatility_result,
        liquidity_result=liquidity_result,
        order_block_result=order_block_result,
        fvg_engulfing_result=fvg_engulfing_result,
        targeting_result=targeting_result,
        semantic_targeting_result=semantic_targeting_result,
    )
