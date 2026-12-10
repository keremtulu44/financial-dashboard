"""Servis testleri: uçtan uca üretim, damgalama ve hata yalıtımı."""

from __future__ import annotations

import json

import pytest

from _ai_briefing_test_data import make_fake_workspace
from financial_dashboard.ai_briefing.digest import build_digest
from financial_dashboard.ai_briefing.journal import BriefingJournal
from financial_dashboard.ai_briefing.models import (
    STATUS_FLAGGED,
    STATUS_INVALID_RESPONSE,
    STATUS_OK,
    STATUS_PROVIDER_ERROR,
)
from financial_dashboard.ai_briefing.provider import ScriptedProvider
from financial_dashboard.ai_briefing.service import BriefingService
from test_ai_briefing_validator import make_response


def make_service(tmp_path, responses, workspace_factory=None) -> tuple[BriefingService, BriefingJournal]:
    journal = BriefingJournal(tmp_path / "journal")
    provider = ScriptedProvider(responses=tuple(responses))
    service = BriefingService(
        provider,
        journal,
        workspace_factory=workspace_factory or (lambda symbol: make_fake_workspace(symbol)),
    )
    return service, journal


def test_generate_from_digest_saves_valid_record(tmp_path) -> None:
    service, journal = make_service(tmp_path, [make_response()])
    digest = build_digest(make_fake_workspace())
    record = service.generate_from_digest(digest, day="2026-12-10")

    assert record["status"] == STATUS_OK
    assert record["briefing"]["direction"] == "LONG"
    assert record["template"] == "gunluk_bist"
    saved = journal.load("2026-12-10", "THYAO")
    assert saved is not None
    assert saved["provider"]["provider_id"] == "scripted"
    assert saved["digest"]["symbol"] == "THYAO"


def test_generate_records_selected_template(tmp_path) -> None:
    service, journal = make_service(tmp_path, [make_response()])
    record = service.generate_from_digest(
        build_digest(make_fake_workspace()), day="2026-12-10", template="hafta_sonu"
    )
    assert record["template"] == "hafta_sonu"
    assert journal.load("2026-12-10", "THYAO")["template"] == "hafta_sonu"


def test_generate_rejects_unknown_template(tmp_path) -> None:
    service, _ = make_service(tmp_path, [make_response()])
    with pytest.raises(ValueError):
        service.generate_from_digest(
            build_digest(make_fake_workspace()), day="2026-12-10", template="uydurma"
        )


def test_generate_flags_unsourced_response(tmp_path) -> None:
    bad = json.dumps(
        {
            "summary": "Fiyat 999.0 seviyesinden döndü [K:TGT/price].",
            "direction": "LONG",
            "confidence": 90,
            "confidence_note": "",
            "trade_plan": {},
            "key_risks": [],
            "evidence_gaps": [],
            "cited_evidence_ids": ["TGT/price"],
        },
        ensure_ascii=False,
    )
    service, _ = make_service(tmp_path, [bad])
    record = service.generate_from_digest(build_digest(make_fake_workspace()), day="2026-12-10")
    assert record["status"] == STATUS_FLAGGED
    assert record["flags"], "kaynaksız değer bayrağı bekleniyor"


def test_generate_records_invalid_response(tmp_path) -> None:
    service, journal = make_service(tmp_path, ["<html>oops</html>"])
    record = service.generate_from_digest(build_digest(make_fake_workspace()), day="2026-12-10")
    assert record["status"] == STATUS_INVALID_RESPONSE
    assert journal.load("2026-12-10", "THYAO") is not None


def test_generate_records_provider_error(tmp_path) -> None:
    service, journal = make_service(tmp_path, [])  # yanıt yok → ProviderError
    record = service.generate_from_digest(build_digest(make_fake_workspace()), day="2026-12-10")
    assert record["status"] == STATUS_PROVIDER_ERROR
    assert journal.load("2026-12-10", "THYAO") is not None


def test_generate_many_isolates_workspace_errors(tmp_path) -> None:
    def factory(symbol: str):
        if symbol == "BOZUK":
            raise RuntimeError("cache yok")
        return make_fake_workspace(symbol)

    service, _ = make_service(tmp_path, [make_response(), make_response()], workspace_factory=factory)
    records = service.generate_many(["THYAO", "BOZUK", "GARAN"], day="2026-12-10")
    assert [record["status"] for record in records] == [STATUS_OK, "WORKSPACE_ERROR", STATUS_OK]
