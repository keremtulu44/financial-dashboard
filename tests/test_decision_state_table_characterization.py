"""Characterization tests for the Ham decision state machine.

These pin the *current* observable behaviour of ``HamDashboardDecisionEngine``
across the state space before the if/elif chain is turned into an explicit,
ordered decision table. They are intentionally broad: their job is to fail if
the rewrite changes a single outcome, not to explain the outcomes.
"""

from __future__ import annotations

import itertools

import pandas as pd
import pytest

from financial_dashboard.engines import HamDashboardDecisionEngine
from financial_dashboard.engines.raw_indicator_dashboard import (
    IndicatorEvidence,
    RawDataQuality,
    RawIndicatorSnapshot,
    TrendReason,
    VolumeQuality,
)


def _ev(value: float) -> IndicatorEvidence:
    direction = 1 if value > 0 else -1 if value < 0 else 0
    return IndicatorEvidence(
        value=value,
        valid=True,
        direction=direction,
        pending_direction=0,
        reason=TrendReason.CONFIRMED,
        consistency=90.0,
        movement_strength=min(abs(value), 1.0),
        signed_zone=max(-1.0, min(1.0, value)),
        evidence=value,
        relative_evidence=max(-1.0, min(1.0, value)),
    )


def _raw(price: float, momentum: float, timing: float, flow: float) -> RawIndicatorSnapshot:
    indicators = {
        "PRICE_CONTEXT": _ev(price),
        "MACD": _ev(momentum),
        "MOMENTUM": _ev(momentum),
        "RSI": _ev(momentum),
        "CCI": _ev(momentum),
        "SMI": _ev(momentum),
        "CMF": _ev(flow),
        "OBV": _ev(flow),
        "STOCHASTIC": _ev(timing),
        "STOCH_RSI": _ev(timing),
    }
    relative = [e.relative_evidence or 0.0 for e in indicators.values()]
    return RawIndicatorSnapshot(
        timestamp=pd.Timestamp("2026-08-20 18:00", tz="Europe/Istanbul"),
        data_quality=RawDataQuality.OK,
        volume_quality=VolumeQuality.ADEQUATE,
        volume_coverage=100.0,
        volume_variation=100.0,
        volume_calculable=True,
        volume_reliable=True,
        volume_trust=1.0,
        atr=2.0,
        atr_ratio=1.0,
        price_context=price,
        price_context_valid=True,
        indicators=indicators,
        valid_evidence_count=10,
        up_evidence_count=sum(v >= 0.15 for v in relative),
        down_evidence_count=sum(v <= -0.15 for v in relative),
        strong_up_count=sum(v >= 0.60 for v in relative),
        strong_down_count=sum(v <= -0.60 for v in relative),
        net_evidence_score=0.0,
    )


GRID = (-1.0, -0.6, -0.3, 0.0, 0.3, 0.6, 1.0)


def _states() -> dict[tuple[float, float, float, float], str]:
    """Replay every grid point through one engine to keep weakening history."""
    engine = HamDashboardDecisionEngine()
    out: dict[tuple[float, float, float, float], str] = {}
    for price, momentum, timing, flow in itertools.product(GRID, repeat=4):
        snapshot = engine._decide(_raw(price, momentum, timing, flow))
        out[(price, momentum, timing, flow)] = snapshot.system_state.name
    return out


@pytest.fixture(scope="module")
def grid_states() -> dict[tuple[float, float, float, float], str]:
    return _states()


def test_grid_covers_the_whole_state_machine(grid_states) -> None:
    assert len(grid_states) == len(GRID) ** 4
    reached = set(grid_states.values())
    for required in (
        "NEUTRAL", "HEALTHY_UP", "HEALTHY_DOWN", "STRONG_UP", "STRONG_DOWN",
        "DEVELOPING_UP", "DEVELOPING_DOWN", "PRESSURE_UP", "PRESSURE_DOWN",
        "REACTION_UP", "REACTION_DOWN", "CONFLICT",
    ):
        assert required in reached, f"{required} unreachable from the characterization grid"


def test_state_distribution_is_pinned(grid_states) -> None:
    counts: dict[str, int] = {}
    for state in grid_states.values():
        counts[state] = counts.get(state, 0) + 1
    assert counts == {
        "CONFLICT": 888,
        "NEUTRAL": 481,
        "DEVELOPING_UP": 175,
        "DEVELOPING_DOWN": 175,
        "PRESSURE_UP": 167,
        "PRESSURE_DOWN": 167,
        "HEALTHY_UP": 85,
        "HEALTHY_DOWN": 85,
        "STRONG_UP": 51,
        "STRONG_DOWN": 51,
        "REACTION_UP": 38,
        "REACTION_DOWN": 38,
    }
    assert sum(counts.values()) == len(GRID) ** 4


def test_state_table_order_is_load_bearing(grid_states) -> None:
    """The tuple order *is* the state machine, not documentation.

    Swapping the conflict row with the healthy-up row must change outcomes,
    otherwise the ordering claim in the source would be decoration.
    """

    import financial_dashboard.engines.raw_indicator_dashboard_decision as module

    original = module.STATE_RULES
    names = [row[0] for row in original]
    conflict = names.index("structural conflict")
    healthy_up = names.index("healthy up")
    shuffled = list(original)
    shuffled[conflict], shuffled[healthy_up] = shuffled[healthy_up], shuffled[conflict]

    engine = HamDashboardDecisionEngine()
    try:
        module.STATE_RULES = tuple(shuffled)
        changed = sum(
            1
            for combo in itertools.product(GRID, repeat=4)
            if module._resolve_base_state(
                _facts_for(engine, _raw(*combo))
            ).name
            != grid_states[combo]
        )
    finally:
        module.STATE_RULES = original

    assert changed > 0, "reordering STATE_RULES had no effect; the table is not driving behaviour"


def _facts_for(engine, raw):
    """Build the _StateFacts for one raw snapshot without duplicating _decide."""

    import financial_dashboard.engines.raw_indicator_dashboard_decision as module

    captured = {}
    original = module._resolve_base_state

    def spy(facts):
        captured["facts"] = facts
        return original(facts)

    module._resolve_base_state = spy
    try:
        engine._decide(raw)
    finally:
        module._resolve_base_state = original
    return captured["facts"]
