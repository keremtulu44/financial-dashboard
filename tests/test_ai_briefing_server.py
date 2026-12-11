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
    text = response.text
    assert "Günlük AI Brifing" in text
    assert "Üret" in text
    # görsel bileşenler: seviye haritası, güven göstergesi, yön geçmişi, şablon seçici
    assert "Fiyat Seviye Haritası" in text
    assert "gaugeSVG" in text
    assert "Yön Günlükleri" in text
    assert "templateSelect" in text
    assert 'value="risk_kontrolu"' in text


def test_generate_and_read_day(tmp_path) -> None:
    client = make_client(tmp_path)
    response = client.post(
        "/api/generate",
        json={"date": "2026-12-10", "symbols": ["THYAO"], "template": "risk_kontrolu"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["template"] == "risk_kontrolu"
    records = body["records"]
    assert records[0]["status"] == "OK"
    assert records[0]["template"] == "risk_kontrolu"

    days = client.get("/api/days").json()
    assert "2026-12-10" in days

    day = client.get("/api/day/2026-12-10").json()
    assert day["records"][0]["symbol"] == "THYAO"
    assert day["records"][0]["briefing"]["direction"] == "LONG"

    detail = client.get("/api/briefing/2026-12-10/THYAO").json()
    assert detail["date"] == "2026-12-10"


def test_history_endpoint_returns_daily_series(tmp_path) -> None:
    client = make_client(tmp_path)
    client.post("/api/generate", json={"date": "2026-12-09", "symbols": ["THYAO"]})
    client.post("/api/generate", json={"date": "2026-12-10", "symbols": ["THYAO"]})

    history = client.get("/api/history/THYAO").json()
    assert [item["date"] for item in history] == ["2026-12-09", "2026-12-10"]
    assert history[0]["direction"] == "LONG"
    assert history[0]["confidence"] == 62.0
    assert history[-1]["template"] == "gunluk_bist"


def test_scan_endpoint_and_day_payload(tmp_path) -> None:
    from financial_dashboard.ai_briefing.scan import run_scan

    client = make_client(tmp_path)
    # Aynı günlük kökü üzerinde bağımsız tarama servisi kuralım
    journal = BriefingJournal(tmp_path / "journal")
    provider = ScriptedProvider(responses=(make_response(),))
    scan_service = BriefingService(
        provider, journal, workspace_factory=lambda s: make_fake_workspace(s)
    )
    run_scan(scan_service, ["THYAO", "GARAN"], day="2026-12-10", top_k=1, min_score=45.0)

    client2 = TestClient(create_app(journal=journal, service=None))
    report = client2.get("/api/scan/2026-12-10").json()
    assert len(report["symbols"]) == 2
    assert len(report["selected"]) == 1

    day = client2.get("/api/day/2026-12-10").json()
    assert day["scan"]["selected"] == report["selected"]
    assert client2.get("/api/scan/2026-12-01").status_code == 404

    # Panelde tarama tablosu görünmeli
    assert "Tarama Hunisi" in client2.get("/").text


def test_generate_accepts_singular_symbol(tmp_path) -> None:
    """"{"symbol": "X"} tekil gövde de desteklenmeli (sözleşme: tek sembol ya da liste)."""

    client = make_client(tmp_path)
    response = client.post(
        "/api/generate",
        json={"date": "2026-12-10", "symbol": "THYAO"},
    )
    assert response.status_code == 200
    body = response.json()
    assert [record["symbol"] for record in body["records"]] == ["THYAO"]


def test_generate_environment_error_returns_clean_503(tmp_path) -> None:
    """İzole edilemeyen ortam hataları (panel modu vb.) temiz JSON 503'e dönüşmeli; ham iz fırlatmamalı."""

    from financial_dashboard.ai_briefing.provider import ScriptedProvider
    from financial_dashboard.ai_briefing.service import BriefingService

    journal = BriefingJournal(tmp_path / "journal")
    service = BriefingService(ScriptedProvider(responses=()), journal)

    def boom(*args, **kwargs):
        raise ImportError("No module named 'pandas'")

    service.generate_many = boom  # type: ignore[method-assign]
    client = TestClient(create_app(journal=journal, service=service, symbols=["THYAO"]))
    response = client.post("/api/generate", json={"symbol": "THYAO"})
    assert response.status_code == 503
    assert "pandas" in response.json()["detail"]


def test_generate_rejects_unknown_template(tmp_path) -> None:
    client = make_client(tmp_path)
    response = client.post("/api/generate", json={"template": "uydurma"})
    assert response.status_code == 400


def test_generate_without_service_returns_503(tmp_path) -> None:
    journal = BriefingJournal(tmp_path / "journal")
    client = TestClient(create_app(journal=journal, service=None))
    response = client.post("/api/generate", json={})
    assert response.status_code == 503
    assert "yapılandırılmamış" in response.json()["detail"]
