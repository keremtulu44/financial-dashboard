"""Prompt testleri: kural seti, şema ve kanıt paketinin eksiksizliği."""

from __future__ import annotations

from _ai_briefing_test_data import make_fake_workspace
from financial_dashboard.ai_briefing.digest import build_digest
from financial_dashboard.ai_briefing.prompt import SYSTEM_PROMPT, build_prompt, build_user_prompt


def test_system_prompt_contains_rules_and_schema() -> None:
    assert len(SYSTEM_PROMPT) > 1500, "sistem promptu talimatları kapsayacak kadar uzun olmalı"
    for keyword in (
        "ATIF ZORUNLULUĞU",
        "DEĞER SADAKATİ",
        "TEK GERÇEKLİK",
        "BELİRSİZLİK DÜRÜSTLÜĞÜ",
        "YÖN VE PLAN",
        "trade_plan",
        "cited_evidence_ids",
        "[K:KANIT_ID]",
        "LONG",
        "NEUTRAL",
    ):
        assert keyword in SYSTEM_PROMPT, f"sistem promptunda eksik: {keyword}"


def test_user_prompt_renders_evidence_and_identity() -> None:
    digest = build_digest(make_fake_workspace(symbol="THYAO"))
    user = build_user_prompt(digest)
    assert "THYAO" in user
    assert "KANIT PAKETİ" in user
    assert "TGT/price" in user
    assert "STRUCT/evt/evt-1" in user
    assert "232.5" in user, "an fiyatı kanıt paketinde yer almalı"


def test_build_prompt_returns_pair() -> None:
    digest = build_digest(make_fake_workspace())
    system, user = build_prompt(digest)
    assert system == SYSTEM_PROMPT
    assert user.startswith("SYMBOL: THYAO")
