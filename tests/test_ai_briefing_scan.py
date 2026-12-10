"""Tarama hunisi testleri: süzgeç → seçilen AI çağrıları → scan.json raporu."""

from __future__ import annotations

from _ai_briefing_test_data import make_fake_workspace
from financial_dashboard.ai_briefing.journal import BriefingJournal
from financial_dashboard.ai_briefing.provider import ScriptedProvider
from financial_dashboard.ai_briefing.scan import (
    STATUS_BELOW_THRESHOLD,
    STATUS_SELECTED,
    run_scan,
)
from financial_dashboard.ai_briefing.service import BriefingService
from test_ai_briefing_significance import make_weak_workspace
from test_ai_briefing_validator import make_response


def make_scan_env(tmp_path, symbols_factory):
    journal = BriefingJournal(tmp_path / "journal")
    provider = ScriptedProvider(responses=(make_response(),) * 5)
    service = BriefingService(provider, journal, workspace_factory=symbols_factory)
    return service, provider, journal


def test_scan_sends_only_selected_symbols_to_ai(tmp_path) -> None:
    def factory(symbol: str):
        return make_weak_workspace(symbol) if symbol == "ZAYIF" else make_fake_workspace(symbol)

    service, provider, journal = make_scan_env(tmp_path, factory)
    report = run_scan(
        service,
        ["GUCLU", "ZAYIF", "IKINCI"],
        day="2026-12-10",
        top_k=1,
        min_score=45.0,
    )

    assert report["selected"] == ["GUCLU"]
    assert len(provider.calls) == 1, "elendiği halde AI çağrısı yapılmamalı"
    statuses = {item["symbol"]: item["status"] for item in report["symbols"]}
    assert statuses["GUCLU"] == STATUS_SELECTED
    assert statuses["ZAYIF"] == STATUS_BELOW_THRESHOLD
    assert statuses["IKINCI"] == "OUT_OF_TOP_K"

    saved = journal.load_scan("2026-12-10")
    assert saved is not None and saved["selected"] == ["GUCLU"]
    # scan.json brifing kaydı olarak görünmemeli
    assert [record["symbol"] for record in journal.load_day("2026-12-10")] == ["GUCLU"]


def test_scan_attaches_context_and_briefing_status(tmp_path) -> None:
    from _ai_briefing_test_data import make_fake_workspace

    service, provider, journal = make_scan_env(tmp_path, lambda s: make_fake_workspace(s))
    report = run_scan(service, ["THYAO"], day="2026-12-10", top_k=3, min_score=10.0)

    assert report["symbols"][0]["briefing_status"] == "OK"
    record = journal.load("2026-12-10", "THYAO")
    assert record["digest"]["scan"]["score"] >= 45
    assert record["digest"]["scan"]["reasons"]
    # AI'ya giden promptta tarama gerekçesi yer almalı
    user_prompt = provider.calls[0]["user"]
    assert "scan" in user_prompt or "taze" in user_prompt


def test_scan_refresh_fn_runs_per_symbol(tmp_path) -> None:
    from _ai_briefing_test_data import make_fake_workspace

    calls: list[str] = []

    def refresh(symbol: str):
        calls.append(symbol)
        return ["1d:yahoo"]

    service, _, _ = make_scan_env(tmp_path, lambda s: make_fake_workspace(s))
    report = run_scan(
        service, ["THYAO", "GARAN"], day="2026-12-10", top_k=5, min_score=10.0, refresh_fn=refresh
    )
    assert calls == ["THYAO", "GARAN"]
    assert report["refresh_notes"]["THYAO"] == ["1d:yahoo"]


def test_scan_isolates_workspace_errors(tmp_path) -> None:
    from _ai_briefing_test_data import make_fake_workspace

    def factory(symbol: str):
        if symbol == "BOZUK":
            raise RuntimeError("cache yok")
        return make_fake_workspace(symbol)

    service, provider, _ = make_scan_env(tmp_path, factory)
    report = run_scan(service, ["BOZUK", "THYAO"], day="2026-12-10", top_k=3, min_score=10.0)
    statuses = {item["symbol"]: item["status"] for item in report["symbols"]}
    assert statuses["BOZUK"] == "WORKSPACE_ERROR"
    assert statuses["THYAO"] == STATUS_SELECTED
    assert len(provider.calls) == 1
