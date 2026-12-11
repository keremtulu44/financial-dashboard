"""Digest çıkarımı testleri: kanıt kaydı, alan yalıtımı, kırpma limitleri."""

from __future__ import annotations

from types import SimpleNamespace

from _ai_briefing_test_data import make_fake_workspace
from financial_dashboard.ai_briefing.digest import MAX_STRUCTURE_EVENTS, build_digest


def test_digest_registers_core_evidence_ids() -> None:
    digest = build_digest(make_fake_workspace())
    ids = digest.registry.known_ids()
    expected = {
        "PRESSURE",
        "STRUCT/prog-up",
        "STRUCT/prog-down",
        "STRUCT/evt/evt-1",
        "LOC/state",
        "LOC/zone/zone-1",
        "LOC/conflict/conf-1",
        "OBS",
        "SUP/lifecycle",
        "VOLAT/1h",
        "HAM/1d",
        "VOL/1d",
        "VOL/1d/link/0",
        "LIQ/liq-1",
        "OB/ob-1",
        "FVG/fvg-1",
        "TGT/price",
        "TGT/atr",
        "TGT/cluster/cluster-1",
        "TGT/nearest_up",
        "SEM/obj/obj-1",
        "SEM/zone/rz-1",
    }
    assert expected.issubset(ids), f"eksik kanıt kimlikleri: {sorted(expected - ids)}"


def test_digest_collects_numbers_with_precision() -> None:
    digest = build_digest(make_fake_workspace())
    numbers = digest.registry.number_set()
    for value in (232.5, 230.0, 225.0, 241.0, 5.2, 0.82):
        assert value in numbers, f"{value} kanıt sayılarında yok"


def test_digest_payload_carries_domain_status_and_symbol() -> None:
    digest = build_digest(make_fake_workspace(symbol="GARAN"))
    assert digest.symbol == "GARAN"
    assert digest.payload["domain_status"]["ham"] == "READY"
    assert digest.payload["domains"]["targeting"]["current_price"] == 232.5
    assert digest.as_of is not None


def test_digest_isolates_broken_domain() -> None:
    class Broken:
        @property
        def timeframe_replays(self):  # pragma: no cover - hata yolu
            raise ValueError("bozuk ham verisi")

    workspace = make_fake_workspace()
    workspace.ham_result = Broken()
    digest = build_digest(workspace)
    assert "ham" in digest.payload.get("domain_errors", {})
    assert digest.payload["domain_status"]["volume"] == "READY"
    assert "PRESSURE" in digest.registry.known_ids()


def test_digest_oversized_lists_are_capped_and_counted() -> None:
    workspace = make_fake_workspace()
    events = []
    for index in range(MAX_STRUCTURE_EVENTS + 5):
        events.append(
            SimpleNamespace(
                event_uid=f"evt-{index}",
                timeframe="1h",
                scope="EXTERNAL",
                event_type="BOS",
                direction="UP",
                confirmed_at="2026-12-10T17:45:00",
                broken_level=230.0 + index,
                origin_price=220.0,
                quality=0.5,
                bos_maturity="CONTINUATION",
                confirmation_status="CONFIRMED",
                relevance="ACTIVE",
            )
        )
    workspace.observer.structure.latest_external_events = tuple(events)
    digest = build_digest(workspace)
    kept = digest.payload["domains"]["structure"]["latest_external_events"]
    assert len(kept) == MAX_STRUCTURE_EVENTS
    assert digest.payload["omitted_counts"]["market_structure"] == 5
