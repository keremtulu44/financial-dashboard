"""Uçtan uca gözlemevi test paketi (4. Aşama).

HTTP arayüzü (FastAPI TestClient üzerinden, canlı sunucuya bağımlı değil):
- tüm uçların HTTP 200 ve şema kontratı
- zero-lookahead & determinizm kanıtı
- 11 domain çıktısının eksiksizliği
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from financial_dashboard.api.app import app

client = TestClient(app, raise_server_exceptions=False)

SYMBOL = "THYAO"
TIMEFRAME = "1d"


def test_health() -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["saat_rng_yok"] is True
    assert "1d" in data["timeframes"]


def test_inventory() -> None:
    r = client.get("/api/inventory")
    assert r.status_code == 200
    data = r.json()
    assert data["dal"] == "arena/b8a61f2d-financial-dashboard"
    assert "boyut" in data and "veri" in data and "domainler" in data
    assert len(data["domainler"]) == 15
    assert data["veri"]["toplam_bar"] > 0


def test_symbols() -> None:
    r = client.get("/api/symbols")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data["symbols"], list)
    assert len(data["symbols"]) > 0


def test_ui_root() -> None:
    r = client.get("/")
    assert r.status_code == 200
    assert "KANTİTATİF SİSTEM ENVANTERİ" in r.text
    assert "GÖZLEMEVİ" in r.text


def test_orchestration_has_11_domains() -> None:
    r = client.get(f"/api/orchestration/{SYMBOL}?timeframe={TIMEFRAME}")
    assert r.status_code == 200
    data = r.json()
    assert data["symbol"] == SYMBOL
    assert data["timeframe"] == TIMEFRAME
    assert "decision" in data
    assert "durum" in data["decision"] and "yon" in data["decision"]
    assert "domains" in data
    assert len(data["domains"]) == 11
    assert all(d["durum"] in ("READY", "ERROR") for d in data["domains"])
    ids = {d["id"] for d in data["domains"]}
    expected = {
        "observer", "compression_structure", "ham", "volume", "stabil_support",
        "volatility", "liquidity", "order_block", "fvg_engulfing",
        "targeting", "semantic_targeting",
    }
    assert expected == ids


def test_cascade() -> None:
    r = client.get(f"/api/cascade/{SYMBOL}")
    assert r.status_code == 200
    data = r.json()
    assert data["symbol"] == SYMBOL
    assert len(data["cascade"]) == 5  # 1d, 4h, 2h, 1h, 30m
    assert "alignment" in data and "synthesis" in data
    assert "counts" in data and set(data["counts"]) == {"up", "down", "neutral"}


def test_layers() -> None:
    r = client.get(f"/api/layers/{SYMBOL}/{TIMEFRAME}?limit=100")
    assert r.status_code == 200
    data = r.json()
    assert data["symbol"] == SYMBOL
    assert data["timeframe"] == TIMEFRAME
    assert "swing_highs" in data and "swing_lows" in data and "fvgs" in data


def test_outcome_zero_lookahead() -> None:
    """Outcome yalnızca seçilen bar'dan sonraki mumları kullanır (zero-lookahead)."""
    r = client.get(f"/api/outcome/{SYMBOL}/{TIMEFRAME}?bar_index=100&horizons=5,10")
    assert r.status_code == 200
    data = r.json()
    assert data["symbol"] == SYMBOL
    assert data["timeframe"] == TIMEFRAME
    assert data["bar_index"] == 100
    assert "entry_price" in data and "entry_timestamp" in data
    horizons = data["horizons"]
    assert "5" in horizons and "10" in horizons
    for key in ("5", "10"):
        res = horizons[key]
        if "error" in res:
            continue
        assert "forward_return_pct" in res
        assert "mfe_pct" in res
        assert "mae_pct" in res
        assert res["future_bars"] == int(key)


def test_outcome_last_bar_no_future() -> None:
    """Son bar için gelecek bar yoksa 'yetersiz veri' döner (zero-lookahead kanıtı)."""
    r = client.get(f"/api/outcome/{SYMBOL}/{TIMEFRAME}?bar_index=-1&horizons=5")
    assert r.status_code == 200
    data = r.json()
    res = data["horizons"]["5"]
    assert "error" in res


def test_scanner() -> None:
    r = client.get(f"/api/scanner?timeframe={TIMEFRAME}&symbols={SYMBOL},AKBNK")
    assert r.status_code == 200
    data = r.json()
    assert data["timeframe"] == TIMEFRAME
    assert data["count"] == 2
    for s in data["symbols"]:
        assert "symbol" in s and "decision" in s
        dec = s["decision"]
        assert "durum" in dec and "yon" in dec and "kalite" in dec


def test_architecture() -> None:
    r = client.get(f"/api/architecture/lineage?symbol={SYMBOL}")
    assert r.status_code == 200
    data = r.json()
    assert len(data["katmanlar"]) == 4
    for layer in data["katmanlar"]:
        assert "ad" in layer and "dosya_yolu" in layer and "bagimlilik_dogrulama" in layer
    for kural in data["kurallar"]:
        assert kural["durum"] == "PASS"
    assert "canli_payload" in data
    assert data["canli_payload"]["symbol"] == SYMBOL


def test_replay_determinism() -> None:
    """Aynı sembol + bar_index iki kez çağrıldığında birebir aynı sonuç (determinizm)."""
    r1 = client.get(f"/api/replay/{SYMBOL}/{TIMEFRAME}?bar_index=50")
    r2 = client.get(f"/api/replay/{SYMBOL}/{TIMEFRAME}?bar_index=50")
    assert r1.status_code == 200
    assert r2.status_code == 200
    d1, d2 = r1.json(), r2.json()
    assert d1["zero_lookahead"] is True
    assert d1["bar_index"] == 50 and d2["bar_index"] == 50
    assert d1["state"] == d2["state"], "determinizm bozuldu: iki çağrı farklı karar üretti"
    assert d1["bar"] == d2["bar"]
