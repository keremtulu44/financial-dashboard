"""Prompt testleri: kural seti, kalibrasyon, şablonlar ve kanıt paketi."""

from __future__ import annotations

import pytest

from _ai_briefing_test_data import make_fake_workspace
from financial_dashboard.ai_briefing.digest import build_digest
from financial_dashboard.ai_briefing.prompt import (
    DEFAULT_TEMPLATE,
    SYSTEM_PROMPT,
    available_templates,
    build_prompt,
    build_user_prompt,
    load_template,
)


def test_system_prompt_contains_rules_and_schema() -> None:
    assert len(SYSTEM_PROMPT) > 3000, "sistem promptu talimatları kapsayacak kadar uzun olmalı"
    for keyword in (
        "ATIF ZORUNLULUĞU",
        "DEĞER SADAKATİ",
        "TEK GERÇEKLİK",
        "BELİRSİZLİK DÜRÜSTLÜĞÜ",
        "YÖN VE PLAN",
        "ALAN YAZIM REHBERİ",
        "GÜVEN KALİBRASYONU",
        "YÖN KARAR YARDIMI",
        "BİÇİM ÖRNEĞİ",
        "trade_plan",
        "cited_evidence_ids",
        "[K:KANIT_ID]",
        "LONG",
        "NEUTRAL",
    ):
        assert keyword in SYSTEM_PROMPT, f"sistem promptunda eksik: {keyword}"


def test_system_prompt_has_calibration_and_direction_guides() -> None:
    # Güven kalibrasyonu aralıkları ve NEUTRAL dürüstlüğü açıkça tarif edilmeli
    for fragment in ("0-20", "21-40", "41-60", "61-80", "81-100", "NEUTRAL bir başarısızlık değil"):
        assert fragment in SYSTEM_PROMPT, f"kalibrasyon/yön rehberinde eksik: {fragment}"


def test_available_templates_lists_bundled_skills() -> None:
    names = available_templates()
    for expected in ("gunluk_bist", "risk_kontrolu", "hafta_sonu"):
        assert expected in names


def test_load_template_reads_markdown_addendum() -> None:
    text = load_template("risk_kontrolu")
    assert "RİSK KONTROLÜ" in text
    assert "invalidation" in text
    with pytest.raises(ValueError):
        load_template("olmayan_sema")
    with pytest.raises(ValueError):
        load_template("../etc/passwd")


def test_user_prompt_renders_evidence_and_identity() -> None:
    digest = build_digest(make_fake_workspace(symbol="THYAO"))
    user = build_user_prompt(digest)
    assert "THYAO" in user
    assert "KANIT PAKETİ" in user
    assert f"BRIFING_TURU: {DEFAULT_TEMPLATE}" in user
    assert "TGT/price" in user
    assert "STRUCT/evt/evt-1" in user
    assert "232.5" in user, "an fiyatı kanıt paketinde yer almalı"


def test_build_prompt_merges_base_and_template() -> None:
    digest = build_digest(make_fake_workspace())
    system, user = build_prompt(digest, template="hafta_sonu")
    assert system.startswith(SYSTEM_PROMPT)
    assert "HAFTA SONU DEĞERLENDİRMESİ" in system
    assert user.startswith("SYMBOL: THYAO")
    assert "BRIFING_TURU: hafta_sonu" in user
