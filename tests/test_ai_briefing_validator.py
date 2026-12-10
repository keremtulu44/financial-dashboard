"""Doğrulayıcı testleri: atıf/sayı kuralları ve ⚠ "kaynaksız" damgaları."""

from __future__ import annotations

import json

from financial_dashboard.ai_briefing.models import (
    FLAG_INVALID_DIRECTION,
    FLAG_INVALID_JSON,
    FLAG_PLAN_LEVEL_UNSOURCED,
    FLAG_UNCITED_NUMBER_CLAIM,
    FLAG_UNKNOWN_CITATION,
    FLAG_UNSOURCED_NUMBER,
    STATUS_FLAGGED,
    STATUS_INVALID_RESPONSE,
    STATUS_OK,
    EvidenceFact,
    EvidenceRegistry,
)
from financial_dashboard.ai_briefing.validator import validate_briefing


def make_registry() -> EvidenceRegistry:
    return EvidenceRegistry(
        facts=(
            EvidenceFact("STRUCT/evt/evt-1", "market_structure", "BOS", numbers=(230.0, 0.82)),
            EvidenceFact("TGT/price", "targeting", "an fiyat", numbers=(232.5,)),
            EvidenceFact("PRESSURE", "pressure", "baskı"),
            EvidenceFact("LIQ/liq-1", "liquidity", "likidite", numbers=(225.0, 240.0, 242.0)),
        )
    )


def make_response(**overrides) -> str:
    data = {
        "summary": "Yapı 4h zaman diliminde yukarı döndü [K:STRUCT/evt/evt-1]. Fiyat 232.5 seviyesinde [K:TGT/price].",
        "direction": "LONG",
        "confidence": 62,
        "confidence_note": "Kanıt yoğunluğu orta seviyede [K:PRESSURE].",
        "trade_plan": {
            "note": "Bu bir görüş taslağıdır [K:TGT/price].",
            "entry_zone": {"low": 230.0, "high": 232.5},
            "stop": 225.0,
            "targets": [{"price": 240.0, "basis_evidence": "[K:LIQ/liq-1]"}],
            "invalidation": "225.0 altı kapanış planı geçersiz kılar [K:STRUCT/evt/evt-1].",
        },
        "key_risks": [{"text": "Likidite süpürmesi riski [K:LIQ/liq-1]", "evidence": "[K:LIQ/liq-1]"}],
        "evidence_gaps": ["30m hacim verisi eksik"],
        "cited_evidence_ids": ["STRUCT/evt/evt-1", "TGT/price", "PRESSURE", "LIQ/liq-1"],
    }
    data.update(overrides)
    return json.dumps(data, ensure_ascii=False)


def test_valid_response_passes_clean() -> None:
    document = validate_briefing(make_response(), make_registry())
    assert document.status == STATUS_OK
    assert document.flags == ()
    assert document.direction == "LONG"
    assert document.confidence == 62.0


def test_fenced_json_is_accepted() -> None:
    document = validate_briefing("```json\n" + make_response() + "\n```", make_registry())
    assert document.status == STATUS_OK


def test_unknown_citation_is_flagged() -> None:
    response = make_response(
        summary="Güçlü görünüm devam ediyor [K:STRUCT/evt/uydurma]. Fiyat 232.5 [K:TGT/price]."
    )
    document = validate_briefing(response, make_registry())
    assert document.status == STATUS_FLAGGED
    assert any(flag.code == FLAG_UNKNOWN_CITATION for flag in document.flags)


def test_fabricated_number_is_flagged_unsourced() -> None:
    response = make_response(summary="Fiyat 999.0 seviyesinden tepki verdi [K:TGT/price].")
    document = validate_briefing(response, make_registry())
    assert document.status == STATUS_FLAGGED
    assert any(flag.code == FLAG_UNSOURCED_NUMBER for flag in document.flags)


def test_number_without_citation_is_flagged() -> None:
    response = make_response(summary="Fiyat 232.5 seviyesinde tutunuyor.")
    document = validate_briefing(response, make_registry())
    assert document.status == STATUS_FLAGGED
    assert any(flag.code == FLAG_UNCITED_NUMBER_CLAIM for flag in document.flags)


def test_timeframe_date_and_time_tokens_are_not_flagged() -> None:
    response = make_response(
        summary="4h BOS kırılımı 2026-12-10 18:00 mumunda onaylandı [K:STRUCT/evt/evt-1]."
    )
    document = validate_briefing(response, make_registry())
    assert document.status == STATUS_OK, [flag.to_dict() for flag in document.flags]


def test_plan_level_must_match_evidence() -> None:
    response = make_response()
    data = json.loads(response)
    data["trade_plan"]["stop"] = 111.0
    document = validate_briefing(json.dumps(data, ensure_ascii=False), make_registry())
    assert document.status == STATUS_FLAGGED
    assert any(flag.code == FLAG_PLAN_LEVEL_UNSOURCED for flag in document.flags)


def test_rounded_display_value_matches_registry() -> None:
    """Kanıt değeri tam hassasiyetliyken metinde ".6g" yuvarlamasıyla görünüyorsa damgalanmaz."""

    registry = EvidenceRegistry(
        facts=(
            EvidenceFact("LIQ/liq-1", "liquidity", "hedef", numbers=(170.6528633,)),
            EvidenceFact("TGT/price", "targeting", "an fiyat", numbers=(184.85, 232.5)),
            EvidenceFact("PRESSURE", "pressure", "baskı"),
            EvidenceFact("STRUCT/evt/evt-1", "market_structure", "BOS"),
        )
    )
    data = json.loads(make_response())
    data["summary"] = "Aşağıda 170.653 yakın hedef bölgesi öne çıkıyor [K:LIQ/liq-1]."
    data["trade_plan"]["entry_zone"] = {"low": None, "high": 184.85}
    data["trade_plan"]["stop"] = None
    data["trade_plan"]["targets"] = [
        {"price": 170.653, "basis_evidence": "[K:LIQ/liq-1]"},
    ]
    data["trade_plan"]["invalidation"] = "Yapı tersine dönerse plan geçersizdir."
    document = validate_briefing(json.dumps(data, ensure_ascii=False), registry)
    assert document.status == STATUS_OK, [flag.to_dict() for flag in document.flags]


def test_ambiguous_grouping_reading_matches_registry() -> None:
    """"1.250" gibi belirsiz kalıplar hem ondalık hem binlik okunabilir; kanıt değeri hangisiyle eşleşiyorsa o kabul edilir."""

    registry = EvidenceRegistry(
        facts=(
            EvidenceFact("PRESSURE", "pressure", "hacim", numbers=(1250.0,)),
            EvidenceFact("TGT/price", "targeting", "an fiyat", numbers=(232.5,)),
            EvidenceFact("LIQ/liq-1", "liquidity", "likidite"),
            EvidenceFact("STRUCT/evt/evt-1", "market_structure", "BOS"),
        )
    )
    data = json.loads(make_response())
    data["summary"] = "Hacim 1.250 milyon seviyesinde [K:PRESSURE]. Fiyat 232.5 [K:TGT/price]."
    data["trade_plan"]["targets"] = []
    data["trade_plan"]["entry_zone"] = {"low": None, "high": 232.5}
    data["trade_plan"]["stop"] = None
    data["trade_plan"]["invalidation"] = "Yapı tersine dönerse plan geçersizdir."
    document = validate_briefing(json.dumps(data, ensure_ascii=False), registry)
    assert document.status == STATUS_OK, [flag.to_dict() for flag in document.flags]


def test_citation_with_colon_in_evidence_id() -> None:
    """"K:..." atıflarında iki nokta içeren olay kimlikleri (STRUCT/evt/SEMBOL:1d:EXTERNAL:5) tanınmalı."""

    registry = EvidenceRegistry(
        facts=(
            EvidenceFact("STRUCT/evt/KCHOL:1d:EXTERNAL:5", "market_structure", "BOS", numbers=(174.39,)),
            EvidenceFact("TGT/price", "targeting", "an fiyat", numbers=(232.5,)),
            EvidenceFact("PRESSURE", "pressure", "baskı"),
            EvidenceFact("LIQ/liq-1", "liquidity", "likidite"),
        )
    )
    data = json.loads(make_response())
    data["summary"] = (
        "Son yapı olayı 174.39 seviyesinin kırılımıyla doğrulandı "
        "[K:STRUCT/evt/KCHOL:1d:EXTERNAL:5]. Fiyat 232.5 seviyesinde [K:TGT/price]."
    )
    data["trade_plan"]["entry_zone"] = {"low": None, "high": 232.5}
    data["trade_plan"]["stop"] = None
    data["trade_plan"]["targets"] = []
    data["trade_plan"]["invalidation"] = "Yapı tersine dönerse plan geçersizdir."
    data["cited_evidence_ids"] = ["STRUCT/evt/KCHOL:1d:EXTERNAL:5", "TGT/price"]
    document = validate_briefing(json.dumps(data, ensure_ascii=False), registry)
    assert document.status == STATUS_OK, [flag.to_dict() for flag in document.flags]


def test_invalid_direction_falls_back_to_neutral() -> None:
    document = validate_briefing(make_response(direction="STRONG_LONG"), make_registry())
    assert document.direction == "NEUTRAL"
    assert any(flag.code == FLAG_INVALID_DIRECTION for flag in document.flags)


def test_invalid_json_returns_invalid_response() -> None:
    document = validate_briefing("üzgünüm, bugün brifing üretemiyorum", make_registry())
    assert document.status == STATUS_INVALID_RESPONSE
    assert any(flag.code == FLAG_INVALID_JSON for flag in document.flags)
