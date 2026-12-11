"""Anlamlılık süzgeci testleri: sinyal puanlaması ve seçim eşikleri."""

from __future__ import annotations

from datetime import datetime

from _ai_briefing_test_data import make_fake_workspace
from financial_dashboard.ai_briefing.digest import build_digest
from financial_dashboard.ai_briefing.significance import (
    DEFAULT_MIN_SCORE,
    evaluate_digest,
)

REFERENCE = datetime(2026, 12, 10, 18, 0, 0)


def make_weak_workspace(symbol: str = "ZAYIF"):
    """Hiçbir anlamlı sinyal içermeyen zayıf workspace."""

    workspace = make_fake_workspace(symbol)
    workspace.observer.structure.latest_external_events = ()
    workspace.observer.structure.upward.stage = "NONE"
    workspace.observer.structure.upward.bos_maturity = "NOT_APPLICABLE"
    workspace.observer.pressure.state = "BALANCED_PRESSURE"
    workspace.observer.pressure.change = "STABLE"
    workspace.observer.location.established_zones = ()
    workspace.observer.location.opposing_conflicts = ()
    workspace.stabil_support_result.snapshot.validity = "NO_SUPPORT"
    workspace.stabil_support_result.snapshot.close_below_support = True
    workspace.volume_result.timeframe_replays[0].event_links = ()
    workspace.volatility_result.by_timeframe["1h"].snapshots[0].early.state = "NONE"
    workspace.targeting_result.clusters = ()
    workspace.targeting_result.nearest_upside_target = None
    workspace.targeting_result.highest_confluence_upside = None
    workspace.targeting_result.nearest_internal_upside_liquidity = None
    workspace.semantic_targeting_result.upside_arrival = None
    workspace.semantic_targeting_result.downside_arrival = None
    return workspace


def test_strong_workspace_scores_above_threshold() -> None:
    digest = build_digest(make_fake_workspace("GUCLU"))
    result = evaluate_digest(digest, reference_time=REFERENCE)
    assert result.has_price is True
    assert result.score >= DEFAULT_MIN_SCORE, result.components
    assert "taze_yapi" in result.components
    assert "yonlu_baski" in result.components
    assert "hedef_yakin" in result.components
    assert any("[K:" in reason for reason in result.reasons), "gerekçeler kanıt atıfı içermeli"


def test_weak_workspace_scores_below_threshold() -> None:
    digest = build_digest(make_weak_workspace())
    result = evaluate_digest(digest, reference_time=REFERENCE)
    assert result.score < DEFAULT_MIN_SCORE, result.components
    assert result.components == {}, result.components


def test_stale_event_gets_no_freshness_points() -> None:
    workspace = make_fake_workspace()
    workspace.observer.structure.latest_external_events[0].confirmed_at = "2026-11-01T10:00:00"
    digest = build_digest(workspace)
    result = evaluate_digest(digest, reference_time=REFERENCE)
    assert "taze_yapi" not in result.components


def test_missing_price_forces_zero() -> None:
    workspace = make_fake_workspace()
    workspace.targeting_result = None
    workspace.semantic_targeting_result = None
    digest = build_digest(workspace)
    result = evaluate_digest(digest, reference_time=REFERENCE)
    assert result.has_price is False
    assert result.score == 0.0
