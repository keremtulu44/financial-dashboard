"""Günlük (journal) testleri: kayıt, okuma ve önceki gün karşılaştırması."""

from __future__ import annotations

import pytest

from financial_dashboard.ai_briefing.journal import BriefingJournal, normalize_date, normalize_symbol


def test_normalize_helpers() -> None:
    assert normalize_date("2026-12-10") == "2026-12-10"
    assert normalize_symbol(" thyao ") == "THYAO"
    with pytest.raises(ValueError):
        normalize_date("10.12.2026")


def test_save_load_roundtrip(tmp_path) -> None:
    journal = BriefingJournal(tmp_path / "journal")
    record = {"symbol": "THYAO", "date": "2026-12-10", "status": "OK", "briefing": {"direction": "LONG"}}
    journal.save(record)
    loaded = journal.load("2026-12-10", "THYAO")
    assert loaded is not None
    assert loaded["schema_version"] == 1
    assert loaded["briefing"]["direction"] == "LONG"


def test_day_listing_and_previous_day(tmp_path) -> None:
    journal = BriefingJournal(tmp_path / "journal")
    journal.save({"symbol": "THYAO", "date": "2026-12-09", "status": "OK"})
    journal.save({"symbol": "THYAO", "date": "2026-12-10", "status": "OK"})
    journal.save({"symbol": "GARAN", "date": "2026-12-10", "status": "FLAGGED"})

    assert journal.list_days() == ["2026-12-10", "2026-12-09"]
    assert journal.previous_day("2026-12-10") == "2026-12-09"
    assert journal.previous_day("2026-12-09") is None

    day = journal.load_day("2026-12-10")
    assert [record["symbol"] for record in day] == ["GARAN", "THYAO"]

    previous = journal.previous_record("2026-12-10", "THYAO")
    assert previous is not None and previous["date"] == "2026-12-09"
    assert journal.previous_record("2026-12-10", "GARAN") is None
