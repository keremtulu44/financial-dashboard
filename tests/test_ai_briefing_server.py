"""Panel (FastAPI) testleri: sağlık, gün listesi, üretim ve Türkçe sayfa."""

from __future__ import annotations

import pytest

from _ai_briefing_test_data import make_fake_workspace
from financial_dashboard.ai_briefing.journal import BriefingJournal
from financial_dashboard.ai_briefing.provider import ScriptedProvider
from financial_dashboard.ai_briefing.service import BriefingService
from test_ai_briefing_validator import make_response

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from financial_dashboard.ai_briefing.server import create_app  # noqa: E402


def make_client(tmp_path) -> TestClient:
    journal = BriefingJournal(tmp_path / "journal")
    service = BriefingService(
        ScriptedProvider(responses=(make_response(),)),
        journal,
        workspace_factory=lambda symbol: make_fake_workspace(symbol),
    )
    app = create_app(journal=journal, service=service, symbols=["THYAO"])
    return TestClient(app)


def test_healthz(tmp_path) -> None:
    client = make_client(tmp_path)
    response = client.get("/healthz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["generation_enabled"] is True


def test_index_is_turkish_panel(tmp_path) -> None:
    client = make_client(tmp_path)
    response = client.get("/")
    assert response.status_code == 200
    assert "Günlük AI Brifing" in response.text
    assert "Üret" in response.text


def test_generate_and_read_day(tmp_path) -> None:
    client = make_client(tmp_path)
    response = client.post("/api/generate", json={"date": "2026-12-10", "symbols": ["THYAO"]})
    assert response.status_code == 200
    records = response.json()["records"]
    assert records[0]["status"] == "OK"

    days = client.get("/api/days").json()
    assert "2026-12-10" in days

    day = client.get("/api/day/2026-12-10").json()
    assert day["records"][0]["symbol"] == "THYAO"
    assert day["records"][0]["briefing"]["direction"] == "LONG"

    detail = client.get("/api/briefing/2026-12-10/THYAO").json()
    assert detail["date"] == "2026-12-10"


def test_generate_without_service_returns_503(tmp_path) -> None:
    journal = BriefingJournal(tmp_path / "journal")
    client = TestClient(create_app(journal=journal, service=None))
    response = client.post("/api/generate", json={})
    assert response.status_code == 503
    assert "yapılandırılmamış" in response.json()["detail"]
