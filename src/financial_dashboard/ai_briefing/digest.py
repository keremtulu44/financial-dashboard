"""Workspace çıktısından kanıt paketi (digest) çıkarımı.

Her alan (domain) bağımsız çalışır: bir alanın çıkarımı hata verirse brifing düşmez,
alan "domain_status" altında görünür. Çıkan her kayıt EvidenceRegistry'ye eklenir;
doğrulayıcı tüm sayısal iddiaları yalnızca bu kayıttaki değerlerle eşleştirir.

Sözleşme: docs/ai_briefing_contract.md
"""

from __future__ import annotations

import math
from typing import Any, Callable, Iterable

from financial_dashboard.ai_briefing.models import (
    BriefingDigest,
    EvidenceFact,
    EvidenceRegistry,
)

MAX_STRUCTURE_EVENTS = 12
MAX_ZONES = 10
MAX_CONFLICTS = 5
MAX_TARGET_EVIDENCE = 8
MAX_CLUSTERS = 8
MAX_SEMANTIC_ITEMS = 6
MAX_VOLUME_LINKS = 3
MAX_REASONS = 6

_DOMAIN_RESULT_FIELDS = (
    "ham",
    "volume",
    "stabil_support",
    "volatility",
    "liquidity",
    "order_block",
    "fvg_engulfing",
    "targeting",
    "semantic_targeting",
)


# ---------------------------------------------------------------------------
# Genel yardımcılar
# ---------------------------------------------------------------------------

def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    try:
        number = float(value)  # numpy sayısal skalerler için
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        try:
            return str(isoformat())
        except Exception:
            pass
    text = str(value)
    return text or None


def _label(value: Any) -> str | None:
    if value is None:
        return None
    name = getattr(value, "name", None)
    if isinstance(name, str):
        return name
    text = str(value)
    return text or None


def _fmt(value: Any) -> str:
    number = _num(value)
    if number is None:
        return "yok"
    return format(number, ".6g")


def _items(value: Any, limit: int | None = None) -> list[Any]:
    if value is None:
        return []
    try:
        collected = list(value)
    except TypeError:
        return []
    return collected if limit is None else collected[:limit]


class _Builder:
    """Kanıt kaydı biriktirici."""

    def __init__(self) -> None:
        self.facts: list[EvidenceFact] = []
        self.omitted: dict[str, int] = {}
        self.errors: dict[str, str] = {}

    def add(
        self,
        evidence_id: str,
        domain: str,
        label: str,
        *,
        numbers: Iterable[Any] = (),
        text: str = "",
    ) -> None:
        collected: list[float] = []
        for raw in numbers:
            number = _num(raw)
            if number is not None:
                collected.append(number)
        self.facts.append(
            EvidenceFact(
                evidence_id=evidence_id,
                domain=domain,
                label=label,
                text=text,
                numbers=tuple(collected),
            )
        )

    def omit(self, domain: str, hidden: int) -> None:
        if hidden > 0:
            self.omitted[domain] = self.omitted.get(domain, 0) + hidden

    def fail(self, domain: str, error: Exception) -> None:
        self.errors[domain] = f"{type(error).__name__}: {error}"


def _safe(builder: _Builder, domain: str, fn: Callable[[], Any]) -> Any:
    try:
        return fn()
    except Exception as error:  # alan yalıtımı: brifing tek alandan dolayı düşmez
        builder.fail(domain, error)
        return None


# ---------------------------------------------------------------------------
# Observer alanları (baskı, yapı, konum, gözlem)
# ---------------------------------------------------------------------------

def _extract_pressure(observer: Any, builder: _Builder) -> dict[str, Any] | None:
    pressure = getattr(observer, "pressure", None)
    if pressure is None:
        return None
    block = {
        "id": "PRESSURE",
        "state": _label(getattr(pressure, "state", None)),
        "anchor_direction": _label(getattr(pressure, "anchor_direction", None)),
        "lower_timeframe_direction": _label(getattr(pressure, "lower_timeframe_direction", None)),
        "change": _label(getattr(pressure, "change", None)),
        "recovery_status": _label(getattr(pressure, "recovery_status", None)),
        "reasons": [str(reason) for reason in _items(getattr(pressure, "reasons", ()), MAX_REASONS)],
    }
    builder.add(
        "PRESSURE",
        "pressure",
        "MTF baskı ve geri kazanım durumu",
        text=(
            f"state={block['state']} anchor={block['anchor_direction']} "
            f"alt_zaman_dilimi={block['lower_timeframe_direction']} "
            f"degisim={block['change']} geri_kazanim={block['recovery_status']}"
        ),
    )
    return block


def _progression_block(progression: Any) -> dict[str, Any] | None:
    if progression is None:
        return None
    return {
        "stage": _label(getattr(progression, "stage", None)),
        "rank": _num(getattr(progression, "rank", None)),
        "timeframe": getattr(progression, "timeframe", None),
        "event_uid": getattr(progression, "event_uid", None),
        "event_type": getattr(progression, "event_type", None),
        "bos_maturity": _label(getattr(progression, "bos_maturity", None)),
        "directly_confirmed_timeframes": [
            str(tf) for tf in _items(getattr(progression, "directly_confirmed_timeframes", ()))
        ],
    }


def _extract_structure(observer: Any, builder: _Builder) -> dict[str, Any] | None:
    structure = getattr(observer, "structure", None)
    if structure is None:
        return None
    upward = _progression_block(getattr(structure, "upward", None))
    downward = _progression_block(getattr(structure, "downward", None))
    for name, block in (("STRUCT/prog-up", upward), ("STRUCT/prog-down", downward)):
        if block is None:
            continue
        builder.add(
            name,
            "market_structure",
            "yapı ilerlemesi",
            numbers=[block.get("rank")],
            text=(
                f"stage={block.get('stage')} zaman_dilimi={block.get('timeframe')} "
                f"olay={block.get('event_type')} olgunluk={block.get('bos_maturity')}"
            ),
        )

    events: list[dict[str, Any]] = []
    raw_events = _items(getattr(structure, "latest_external_events", ()), MAX_STRUCTURE_EVENTS)
    for event in raw_events:
        uid = str(getattr(event, "event_uid", None) or f"anon-{len(events)}")
        entry = {
            "id": f"STRUCT/evt/{uid}",
            "timeframe": getattr(event, "timeframe", None),
            "scope": _label(getattr(event, "scope", None)),
            "event_type": _label(getattr(event, "event_type", None)),
            "direction": _label(getattr(event, "direction", None)),
            "confirmed_at": _iso(getattr(event, "confirmed_at", None)),
            "broken_level": _num(getattr(event, "broken_level", None)),
            "origin_price": _num(getattr(event, "origin_price", None)),
            "quality": _num(getattr(event, "quality", None)),
            "bos_maturity": _label(getattr(event, "bos_maturity", None)),
            "confirmation_status": _label(getattr(event, "confirmation_status", None)),
            "relevance": _label(getattr(event, "relevance", None)),
        }
        events.append(entry)
        builder.add(
            entry["id"],
            "market_structure",
            f"{entry['timeframe'] or '?'} {entry['event_type'] or 'yapı olayı'}",
            numbers=[entry["broken_level"], entry["origin_price"], entry["quality"]],
            text=(
                f"tur={entry['event_type']} yon={entry['direction']} "
                f"zaman_dilimi={entry['timeframe']} kirilan_seviye={_fmt(entry['broken_level'])} "
                f"baslangic_fiyati={_fmt(entry['origin_price'])} kalite={_fmt(entry['quality'])} "
                f"onay={entry['confirmed_at'] or 'yok'} olgunluk={entry['bos_maturity']}"
            ),
        )
    hidden = len(_items(getattr(structure, "latest_external_events", ()))) - len(events)
    builder.omit("market_structure", hidden)

    return {
        "id": "STRUCT",
        "upward": upward,
        "downward": downward,
        "latest_external_events": events,
        "latest_internal_event_count": len(_items(getattr(structure, "latest_internal_events", ()))),
        "as_of": _iso(getattr(structure, "as_of", None)),
    }


def _zone_entry(zone: Any, index: int) -> dict[str, Any]:
    uid = str(getattr(zone, "zone_uid", None) or f"zone-{index}")
    return {
        "id": f"LOC/zone/{uid}",
        "side": _label(getattr(zone, "side", None)),
        "kind": _label(getattr(zone, "kind", None)),
        "lifecycle": _label(getattr(zone, "lifecycle", None)),
        "timeframe": getattr(zone, "timeframe", None),
        "low": _num(getattr(zone, "low", None)),
        "high": _num(getattr(zone, "high", None)),
        "center": _num(getattr(zone, "center", None)),
        "touches": _num(getattr(zone, "touches", None)),
        "quality": _num(getattr(zone, "quality", None)),
    }


def _extract_location(observer: Any, builder: _Builder) -> dict[str, Any] | None:
    location = getattr(observer, "location", None)
    if location is None:
        return None
    state = _label(getattr(location, "state", None))
    builder.add("LOC/state", "location", "destek/direnç konum durumu", text=f"state={state}")

    zones_raw = sorted(
        _items(getattr(location, "established_zones", ())),
        key=lambda zone: _num(getattr(zone, "quality", None)) or 0.0,
        reverse=True,
    )
    zones = [_zone_entry(zone, index) for index, zone in enumerate(zones_raw[:MAX_ZONES])]
    for entry in zones:
        builder.add(
            entry["id"],
            "location",
            f"{entry['side'] or 'bölge'} {entry['timeframe'] or ''}".strip(),
            numbers=[entry["low"], entry["high"], entry["center"], entry["touches"], entry["quality"]],
            text=(
                f"yan={entry['side']} tur={entry['kind']} yasam={entry['lifecycle']} "
                f"zaman_dilimi={entry['timeframe']} alt={_fmt(entry['low'])} "
                f"ust={_fmt(entry['high'])} merkez={_fmt(entry['center'])} "
                f"dokunus={_fmt(entry['touches'])} kalite={_fmt(entry['quality'])}"
            ),
        )
    builder.omit("location", len(zones_raw) - len(zones))

    conflicts_raw = _items(getattr(location, "opposing_conflicts", ()), MAX_CONFLICTS)
    conflicts: list[dict[str, Any]] = []
    for index, conflict in enumerate(conflicts_raw):
        uid = str(getattr(conflict, "conflict_uid", None) or f"conflict-{index}")
        entry = {
            "id": f"LOC/conflict/{uid}",
            "kind": _label(getattr(conflict, "kind", None)),
            "support_timeframe": getattr(conflict, "support_timeframe", None),
            "resistance_timeframe": getattr(conflict, "resistance_timeframe", None),
            "overlap_low": _num(getattr(conflict, "overlap_low", None)),
            "overlap_high": _num(getattr(conflict, "overlap_high", None)),
            "gap_atr": _num(getattr(conflict, "gap_atr", None)),
        }
        conflicts.append(entry)
        builder.add(
            entry["id"],
            "location",
            "karşıt bölge çatışması",
            numbers=[entry["overlap_low"], entry["overlap_high"], entry["gap_atr"]],
            text=(
                f"tur={entry['kind']} destek_zaman_dilimi={entry['support_timeframe']} "
                f"direnc_zaman_dilimi={entry['resistance_timeframe']} "
                f"ortusme={_fmt(entry['overlap_low'])}-{_fmt(entry['overlap_high'])} "
                f"bosluk_atr={_fmt(entry['gap_atr'])}"
            ),
        )

    return {
        "id": "LOC",
        "state": state,
        "established_zones": zones,
        "opposing_conflicts": conflicts,
        "confluence_count": len(_items(getattr(location, "confluence", ()))),
        "linked_event_count": _num(getattr(location, "linked_event_count", None)),
        "no_match_event_count": _num(getattr(location, "no_match_event_count", None)),
    }


def _extract_observation(observer: Any, builder: _Builder) -> dict[str, Any] | None:
    observation = getattr(observer, "observation", None)
    if observation is None:
        return None
    block = {
        "id": "OBS",
        "state": _label(getattr(observation, "state", None)),
        "tensions": [_label(tension) for tension in _items(getattr(observation, "tensions", ()))],
        "facts": [str(fact) for fact in _items(getattr(observation, "facts", ()), MAX_REASONS)],
    }
    builder.add(
        "OBS",
        "observation",
        "birleşik üç-alan gözlemi",
        text=f"state={block['state']} gerilimler={','.join(block['tensions']) or 'yok'}",
    )
    return block


# ---------------------------------------------------------------------------
# Destek alanları (stabil destek, volatilite, ham, volume, hedef kanıtları)
# ---------------------------------------------------------------------------

def _extract_stabil_support(result: Any, builder: _Builder) -> dict[str, Any] | None:
    snapshot = getattr(result, "snapshot", None)
    if snapshot is None:
        return None
    block = {
        "id": "SUP/lifecycle",
        "timeframe": getattr(result, "timeframe", None),
        "as_of": _iso(getattr(snapshot, "as_of", None)),
        "support_level": _num(getattr(snapshot, "support_level", None)),
        "support_floor": _num(getattr(snapshot, "support_floor", None)),
        "validity": _label(getattr(snapshot, "validity", None)),
        "dynamics": _label(getattr(snapshot, "dynamics", None)),
        "progression": _label(getattr(snapshot, "progression", None)),
        "distance_pct": _num(getattr(snapshot, "distance_pct", None)),
        "distance_atr": _num(getattr(snapshot, "distance_atr", None)),
        "bars_above_support": _num(getattr(snapshot, "bars_above_support", None)),
        "bars_below_support": _num(getattr(snapshot, "bars_below_support", None)),
        "reclaim_count": _num(getattr(snapshot, "reclaim_count", None)),
        "close_below_support": bool(getattr(snapshot, "close_below_support", False)),
        "close_below_floor": bool(getattr(snapshot, "close_below_floor", False)),
    }
    builder.add(
        block["id"],
        "stabil_support",
        "stabil destek yaşam döngüsü",
        numbers=[
            block["support_level"],
            block["support_floor"],
            block["distance_pct"],
            block["distance_atr"],
            block["bars_above_support"],
            block["bars_below_support"],
            block["reclaim_count"],
        ],
        text=(
            f"seviye={_fmt(block['support_level'])} taban={_fmt(block['support_floor'])} "
            f"gecerlilik={block['validity']} dinamik={block['dynamics']} "
            f"ilerleme={block['progression']} mesafe_yuzde={_fmt(block['distance_pct'])} "
            f"mesafe_atr={_fmt(block['distance_atr'])} geri_alma={_fmt(block['reclaim_count'])} "
            f"altinda_kapanis={block['close_below_support']}"
        ),
    )
    return block


def _extract_volatility(result: Any, builder: _Builder) -> dict[str, Any] | None:
    by_timeframe = getattr(result, "by_timeframe", None)
    if not by_timeframe:
        return None
    blocks: dict[str, Any] = {}
    try:
        entries = list(by_timeframe.items())
    except AttributeError:
        return None
    for timeframe, replay in entries:
        snapshots = _items(getattr(replay, "snapshots", ()))
        latest = snapshots[-1] if snapshots else None
        if latest is None:
            continue
        export = getattr(latest, "confirmed_export", None)
        early = getattr(latest, "early", None)
        block = {
            "id": f"VOLAT/{timeframe}",
            "timestamp": _iso(getattr(latest, "timestamp", None)),
            "direction": _num(getattr(export, "direction", None)),
            "direction_bias": _num(getattr(export, "direction_bias", None)),
            "quality": _num(getattr(export, "quality", None)),
            "regime": _num(getattr(export, "regime", None)),
            "band_state": _num(getattr(export, "band_state", None)),
            "fib_state": _num(getattr(export, "fib_state", None)),
            "structure_state": _num(getattr(export, "structure_state", None)),
            "coherence": _num(getattr(export, "coherence", None)),
            "active_swing_direction": _num(getattr(export, "active_swing_direction", None)),
            "active_swing_start": _num(getattr(export, "active_swing_start", None)),
            "active_swing_end": _num(getattr(export, "active_swing_end", None)),
            "break_reference_level": _num(getattr(export, "break_reference_level", None)),
            "early_state": _label(getattr(early, "state", None)),
            "early_evidence_count": _num(getattr(early, "evidence_count", None)),
            "early_displacement_atr": _num(getattr(early, "displacement_atr", None)),
        }
        blocks[str(timeframe)] = block
        builder.add(
            block["id"],
            "volatility",
            f"{timeframe} volatilite/yön geçişi",
            numbers=[
                block["direction"],
                block["direction_bias"],
                block["quality"],
                block["regime"],
                block["active_swing_start"],
                block["active_swing_end"],
                block["break_reference_level"],
                block["early_displacement_atr"],
            ],
            text=(
                f"yon={_fmt(block['direction'])} yon_egilimi={_fmt(block['direction_bias'])} "
                f"kalite={_fmt(block['quality'])} rejim={_fmt(block['regime'])} "
                f"bant={_fmt(block['band_state'])} fib={_fmt(block['fib_state'])} "
                f"yapı={_fmt(block['structure_state'])} uyum={_fmt(block['coherence'])} "
                f"aktif_swing_yon={_fmt(block['active_swing_direction'])} "
                f"aktif_swing={_fmt(block['active_swing_start'])}-{_fmt(block['active_swing_end'])} "
                f"kriz_seviyesi={_fmt(block['break_reference_level'])} "
                f"erken_durum={block['early_state']}"
            ),
        )
    return blocks or None


def _extract_ham(result: Any, builder: _Builder) -> dict[str, Any] | None:
    replays = _items(getattr(result, "timeframe_replays", ()))
    if not replays:
        return None
    blocks: dict[str, Any] = {}
    for replay in replays:
        timeframe = str(getattr(replay, "timeframe", "?"))
        latest = getattr(replay, "latest", None)
        if latest is None:
            continue
        raw = getattr(latest, "raw", None)
        families_obj = getattr(latest, "families", None)
        families: dict[str, Any] = {}
        for family_name in ("price", "momentum", "timing", "flow"):
            family = getattr(families_obj, family_name, None)
            if family is None:
                continue
            families[family_name] = {
                "balance": _num(getattr(family, "balance", None)),
                "activity": _num(getattr(family, "activity", None)),
                "coverage": _num(getattr(family, "coverage", None)),
                "ready": bool(getattr(family, "ready", False)),
                "confidence": _num(getattr(family, "confidence", None)),
            }
        block = {
            "id": f"HAM/{timeframe}",
            "timestamp": _iso(getattr(latest, "timestamp", None)),
            "data_quality": _label(getattr(latest, "data_quality", None)),
            "families": families,
            "atr": _num(getattr(raw, "atr", None)),
            "atr_ratio": _num(getattr(raw, "atr_ratio", None)),
            "price_context": _num(getattr(raw, "price_context", None)),
            "net_evidence_score": _num(getattr(raw, "net_evidence_score", None)),
            "valid_evidence_count": _num(getattr(raw, "valid_evidence_count", None)),
            "up_evidence_count": _num(getattr(raw, "up_evidence_count", None)),
            "down_evidence_count": _num(getattr(raw, "down_evidence_count", None)),
            "volume_trust": _num(getattr(raw, "volume_trust", None)),
        }
        blocks[timeframe] = block
        family_numbers: list[Any] = [
            block["atr"],
            block["atr_ratio"],
            block["price_context"],
            block["net_evidence_score"],
            block["volume_trust"],
        ]
        family_text: list[str] = []
        for family_name, family in families.items():
            family_numbers.extend(family.values())
            family_text.append(
                f"{family_name}(denge={_fmt(family['balance'])} etkinlik={_fmt(family['activity'])} "
                f"kapsam={_fmt(family['coverage'])} hazir={family['ready']})"
            )
        builder.add(
            block["id"],
            "ham",
            f"{timeframe} Ham destek katmanları",
            numbers=family_numbers,
            text=(
                f"veri_kalitesi={block['data_quality']} atr={_fmt(block['atr'])} "
                f"atr_oran={_fmt(block['atr_ratio'])} fiyat_baglam={_fmt(block['price_context'])} "
                f"net_skor={_fmt(block['net_evidence_score'])} "
                f"yukari_kanit={_fmt(block['up_evidence_count'])} "
                f"asagi_kanit={_fmt(block['down_evidence_count'])} "
                + " ".join(family_text)
            ),
        )
    return blocks or None


def _extract_volume(result: Any, builder: _Builder) -> dict[str, Any] | None:
    replays = _items(getattr(result, "timeframe_replays", ()))
    if not replays:
        return None
    blocks: dict[str, Any] = {}
    for replay in replays:
        timeframe = str(getattr(replay, "timeframe", "?"))
        latest = getattr(replay, "latest", None)
        if latest is None:
            continue
        metrics = getattr(latest, "metrics", None)
        block = {
            "id": f"VOL/{timeframe}",
            "timestamp": _iso(getattr(latest, "timestamp", None)),
            "status": _label(getattr(latest, "status", None)),
            "data_quality": _label(getattr(latest, "data_quality", None)),
            "state": _label(getattr(latest, "state", None)),
            "evidence_direction": _num(getattr(latest, "evidence_direction", None)),
            "rvol": _num(getattr(metrics, "rvol", None)),
            "volume_z_score": _num(getattr(metrics, "volume_z_score", None)),
            "volume_level": _label(getattr(metrics, "volume_level", None)),
            "capital_level": _label(getattr(metrics, "capital_level", None)),
            "net_progress_atr": _num(getattr(metrics, "net_progress_atr", None)),
            "directional_efficiency": _num(getattr(metrics, "directional_efficiency", None)),
            "effort_result_class": _label(getattr(metrics, "effort_result_class", None)),
        }
        blocks[timeframe] = block
        builder.add(
            block["id"],
            "volume",
            f"{timeframe} hacim katılımı",
            numbers=[
                block["evidence_direction"],
                block["rvol"],
                block["volume_z_score"],
                block["net_progress_atr"],
                block["directional_efficiency"],
            ],
            text=(
                f"durum={block['status']} veri_kalitesi={block['data_quality']} "
                f"hal={block['state']} kanit_yon={_fmt(block['evidence_direction'])} "
                f"rvol={_fmt(block['rvol'])} hacim_z={_fmt(block['volume_z_score'])} "
                f"hacim_seviye={block['volume_level']} sermaye_seviye={block['capital_level']} "
                f"net_ilerleme_atr={_fmt(block['net_progress_atr'])} "
                f"yon_verimlilik={_fmt(block['directional_efficiency'])} "
                f"cabasonuc={block['effort_result_class']}"
            ),
        )
        links = _items(getattr(replay, "event_links", ()), MAX_VOLUME_LINKS)
        link_blocks: list[dict[str, Any]] = []
        for index, link in enumerate(links):
            link_entry = {
                "id": f"VOL/{timeframe}/link/{index}",
                "event_type": _label(getattr(link, "event_type", None)),
                "relation": _label(getattr(link, "relation", None)),
                "confirmed_at": _iso(getattr(link, "confirmed_at", None)),
                "broken_level": _num(getattr(link, "broken_level", None)),
            }
            link_blocks.append(link_entry)
            builder.add(
                link_entry["id"],
                "volume",
                f"{timeframe} yapı-hacim bağlantısı",
                numbers=[link_entry["broken_level"]],
                text=(
                    f"olay={link_entry['event_type']} iliski={link_entry['relation']} "
                    f"onay={link_entry['confirmed_at'] or 'yok'} "
                    f"kirilan_seviye={_fmt(link_entry['broken_level'])}"
                ),
            )
        if link_blocks:
            block["structure_links"] = link_blocks
    return blocks or None


def _target_evidence_entries(result: Any, builder: _Builder, prefix: str, domain: str) -> list[dict[str, Any]]:
    evidence_items = _items(getattr(result, "evidence", ()))
    ordered = sorted(evidence_items, key=lambda item: bool(getattr(item, "target_eligible", False)), reverse=True)
    kept = ordered[:MAX_TARGET_EVIDENCE]
    builder.omit(domain, len(ordered) - len(kept))
    entries: list[dict[str, Any]] = []
    for index, item in enumerate(kept):
        uid = str(getattr(item, "uid", None) or f"{prefix.lower()}-{index}")
        entry = {
            "id": f"{prefix}/{uid}",
            "timeframe": getattr(item, "timeframe", None),
            "evidence_type": _label(getattr(item, "evidence_type", None)),
            "family": _label(getattr(item, "family", None)),
            "roles": [_label(role) for role in _items(getattr(item, "roles", ()))],
            "low": _num(getattr(item, "low", None)),
            "high": _num(getattr(item, "high", None)),
            "anchor_price": _num(getattr(item, "anchor_price", None)),
            "source_state": _label(getattr(item, "source_state", None)),
            "target_eligible": bool(getattr(item, "target_eligible", False)),
            "confirmed_at": _iso(getattr(item, "confirmed_at", None)),
        }
        entries.append(entry)
        builder.add(
            entry["id"],
            domain,
            f"{entry['timeframe'] or '?'} {entry['evidence_type'] or domain}",
            numbers=[entry["low"], entry["high"], entry["anchor_price"]],
            text=(
                f"tur={entry['evidence_type']} aile={entry['family']} "
                f"roller={','.join(entry['roles']) or 'yok'} zaman_dilimi={entry['timeframe']} "
                f"alt={_fmt(entry['low'])} ust={_fmt(entry['high'])} "
                f"capa={_fmt(entry['anchor_price'])} kaynak_hal={entry['source_state']} "
                f"hedef_uygun={entry['target_eligible']} onay={entry['confirmed_at'] or 'yok'}"
            ),
        )
    return entries


# ---------------------------------------------------------------------------
# Hedefleme alanları
# ---------------------------------------------------------------------------

def _cluster_entry(cluster: Any, index: int) -> dict[str, Any]:
    identity = str(getattr(cluster, "identity", None) or f"cluster-{index}")
    return {
        "id": f"TGT/cluster/{identity}",
        "side": _label(getattr(cluster, "side", None)),
        "kind": _label(getattr(cluster, "kind", None)),
        "quality": _label(getattr(cluster, "quality", None)),
        "envelope_low": _num(getattr(cluster, "envelope_low", None)),
        "envelope_high": _num(getattr(cluster, "envelope_high", None)),
        "core_low": _num(getattr(cluster, "core_low", None)),
        "core_high": _num(getattr(cluster, "core_high", None)),
        "liquidity_anchor": _num(getattr(cluster, "liquidity_anchor", None)),
        "distance_price": _num(getattr(cluster, "distance_price", None)),
        "distance_percent": _num(getattr(cluster, "distance_percent", None)),
        "distance_atr": _num(getattr(cluster, "distance_atr", None)),
        "independent_origin_count": _num(getattr(cluster, "independent_origin_count", None)),
        "raw_source_count": _num(getattr(cluster, "raw_source_count", None)),
        "timeframes_present": [str(tf) for tf in _items(getattr(cluster, "timeframes_present", ()))],
        "roles_present": [_label(role) for role in _items(getattr(cluster, "roles_present", ()))],
    }


def _extract_targeting(result: Any, builder: _Builder) -> dict[str, Any] | None:
    if result is None:
        return None
    current_price = _num(getattr(result, "current_price", None))
    reference_atr = _num(getattr(result, "reference_atr", None))
    builder.add(
        "TGT/price",
        "targeting",
        "referans an fiyatı",
        numbers=[current_price],
        text=f"an_fiyat={_fmt(current_price)}",
    )
    builder.add(
        "TGT/atr",
        "targeting",
        "referans ATR",
        numbers=[reference_atr],
        text=f"referans_atr={_fmt(reference_atr)}",
    )

    clusters_raw = _items(getattr(result, "clusters", ()))
    clusters = [_cluster_entry(cluster, index) for index, cluster in enumerate(clusters_raw[:MAX_CLUSTERS])]
    for entry in clusters:
        builder.add(
            entry["id"],
            "targeting",
            f"{entry['side'] or 'hedef'} kümesi",
            numbers=[
                entry["envelope_low"],
                entry["envelope_high"],
                entry["core_low"],
                entry["core_high"],
                entry["liquidity_anchor"],
                entry["distance_price"],
                entry["distance_percent"],
                entry["distance_atr"],
                entry["independent_origin_count"],
            ],
            text=(
                f"yan={entry['side']} tur={entry['kind']} kalite={entry['quality']} "
                f"zarf={_fmt(entry['envelope_low'])}-{_fmt(entry['envelope_high'])} "
                f"cekirdek={_fmt(entry['core_low'])}-{_fmt(entry['core_high'])} "
                f"likidite_capa={_fmt(entry['liquidity_anchor'])} "
                f"mesafe={_fmt(entry['distance_price'])} mesafe_yuzde={_fmt(entry['distance_percent'])} "
                f"mesafe_atr={_fmt(entry['distance_atr'])} "
                f"bagimsiz_koken={_fmt(entry['independent_origin_count'])} "
                f"zaman_dilimleri={','.join(entry['timeframes_present']) or 'yok'}"
            ),
        )
    builder.omit("targeting", len(clusters_raw) - len(clusters))

    def cluster_ref(cluster: Any) -> str | None:
        if cluster is None:
            return None
        return str(getattr(cluster, "identity", None))

    refs = {
        "nearest_up": cluster_ref(getattr(result, "nearest_upside_target", None)),
        "nearest_down": cluster_ref(getattr(result, "nearest_downside_target", None)),
        "confluence_up": cluster_ref(getattr(result, "highest_confluence_upside", None)),
        "confluence_down": cluster_ref(getattr(result, "highest_confluence_downside", None)),
    }
    for key, ref in refs.items():
        if ref is None:
            continue
        builder.add(
            f"TGT/{key}",
            "targeting",
            f"{key} hedef referansı",
            text=f"hedef_kumesi={ref}",
        )

    liquidity_refs: dict[str, Any] = {}
    for key, attr in (
        ("internal_up", "nearest_internal_upside_liquidity"),
        ("internal_down", "nearest_internal_downside_liquidity"),
        ("external_up", "nearest_external_upside_liquidity"),
        ("external_down", "nearest_external_downside_liquidity"),
    ):
        item = getattr(result, attr, None)
        if item is None:
            continue
        entry = {
            "id": f"TGT/liq/{key}",
            "uid": str(getattr(item, "uid", None)),
            "timeframe": getattr(item, "timeframe", None),
            "low": _num(getattr(item, "low", None)),
            "high": _num(getattr(item, "high", None)),
            "anchor_price": _num(getattr(item, "anchor_price", None)),
        }
        liquidity_refs[key] = entry
        builder.add(
            entry["id"],
            "targeting",
            f"en yakın likidite ({key})",
            numbers=[entry["low"], entry["high"], entry["anchor_price"]],
            text=(
                f"konum={key} zaman_dilimi={entry['timeframe']} "
                f"alt={_fmt(entry['low'])} ust={_fmt(entry['high'])} capa={_fmt(entry['anchor_price'])}"
            ),
        )

    return {
        "id": "TGT",
        "current_price": current_price,
        "reference_timeframe": getattr(result, "reference_timeframe", None),
        "reference_atr": reference_atr,
        "clusters": clusters,
        "target_refs": refs,
        "liquidity_refs": liquidity_refs,
        "as_of": _iso(getattr(result, "as_of", None)),
    }


def _semantic_item(entry_prefix: str, domain: str, item: Any, index: int, builder: _Builder) -> dict[str, Any]:
    identity = str(getattr(item, "identity", None) or f"{entry_prefix.lower()}-{index}")
    entry = {
        "id": f"SEM/{entry_prefix}/{identity}",
        "kind": _label(getattr(item, "kind", None)),
        "side": _label(getattr(item, "side", None)),
        "behavior": _label(getattr(item, "behavior", None)),
        "low": _num(getattr(item, "low", None)),
        "high": _num(getattr(item, "high", None)),
        "anchor_price": _num(getattr(item, "anchor_price", None)),
        "roles": [_label(role) for role in _items(getattr(item, "roles", ()))],
    }
    builder.add(
        entry["id"],
        domain,
        f"anlamsal {entry_prefix.lower()}",
        numbers=[entry["low"], entry["high"], entry["anchor_price"]],
        text=(
            f"tur={entry['kind']} yan={entry['side']} davranis={entry['behavior']} "
            f"alt={_fmt(entry['low'])} ust={_fmt(entry['high'])} capa={_fmt(entry['anchor_price'])} "
            f"roller={','.join(entry['roles']) or 'yok'}"
        ),
    )
    return entry


def _extract_semantic(result: Any, builder: _Builder) -> dict[str, Any] | None:
    if result is None:
        return None
    objectives = [
        _semantic_item("obj", "semantic_targeting", item, index, builder)
        for index, item in enumerate(_items(getattr(result, "objectives", ()), MAX_SEMANTIC_ITEMS))
    ]
    reactions = [
        _semantic_item("zone", "semantic_targeting", item, index, builder)
        for index, item in enumerate(_items(getattr(result, "reaction_zones", ()), MAX_SEMANTIC_ITEMS))
    ]
    confirmations = [
        _semantic_item("conf", "semantic_targeting", item, index, builder)
        for index, item in enumerate(_items(getattr(result, "confirmations", ()), 4))
    ]

    def objective_ref(attr: str) -> str | None:
        objective = getattr(result, attr, None)
        return str(getattr(objective, "identity", None)) if objective is not None else None

    arrival_blocks: dict[str, Any] = {}
    for key, attr in (("upside", "upside_arrival"), ("downside", "downside_arrival")):
        arrival = getattr(result, attr, None)
        if arrival is None:
            continue
        arrival_blocks[key] = {
            "state": _label(getattr(arrival, "state", None)),
            "conflicts": [_label(conflict) for conflict in _items(getattr(arrival, "conflicts", ()))],
        }

    return {
        "id": "SEM",
        "current_price": _num(getattr(result, "current_price", None)),
        "reference_atr": _num(getattr(result, "reference_atr", None)),
        "objectives": objectives,
        "reaction_zones": reactions,
        "confirmations": confirmations,
        "nearest_upside_objective": objective_ref("nearest_upside_objective"),
        "nearest_downside_objective": objective_ref("nearest_downside_objective"),
        "arrivals": arrival_blocks,
        "as_of": _iso(getattr(result, "as_of", None)),
    }


# ---------------------------------------------------------------------------
# Ana giriş
# ---------------------------------------------------------------------------

def build_digest(workspace: Any) -> BriefingDigest:
    """Bir MarketAnalysisWorkspace çıktısından kanıt paketi üretir."""

    builder = _Builder()
    symbol = str(getattr(workspace, "symbol", "UNKNOWN"))
    timeframes = [str(tf) for tf in _items(getattr(workspace, "timeframes", ()))]

    fingerprint: list[str] = []
    for part in _items(getattr(workspace, "fingerprint", ())):
        fingerprint.append(":".join(str(piece) for piece in _items(part) or [part]))

    domain_status: dict[str, str] = {}
    for field_name in _DOMAIN_RESULT_FIELDS:
        container = getattr(workspace, field_name, None)
        status = _label(getattr(container, "status", None))
        if status is None:
            result_obj = getattr(workspace, f"{field_name}_result", None)
            status = "READY" if result_obj is not None else "UNKNOWN"
        domain_status[field_name] = status

    observer = getattr(workspace, "observer", None)
    pressure = _safe(builder, "pressure", lambda: _extract_pressure(observer, builder))
    structure = _safe(builder, "market_structure", lambda: _extract_structure(observer, builder))
    location = _safe(builder, "location", lambda: _extract_location(observer, builder))
    observation = _safe(builder, "observation", lambda: _extract_observation(observer, builder))

    stabil = _safe(
        builder,
        "stabil_support",
        lambda: _extract_stabil_support(getattr(workspace, "stabil_support_result", None), builder),
    )
    volatility = _safe(
        builder,
        "volatility",
        lambda: _extract_volatility(getattr(workspace, "volatility_result", None), builder),
    )
    ham = _safe(builder, "ham", lambda: _extract_ham(getattr(workspace, "ham_result", None), builder))
    volume = _safe(builder, "volume", lambda: _extract_volume(getattr(workspace, "volume_result", None), builder))
    liquidity = _safe(
        builder,
        "liquidity",
        lambda: _target_evidence_entries(getattr(workspace, "liquidity_result", None), builder, "LIQ", "liquidity"),
    )
    order_block = _safe(
        builder,
        "order_block",
        lambda: _target_evidence_entries(getattr(workspace, "order_block_result", None), builder, "OB", "order_block"),
    )
    fvg = _safe(
        builder,
        "fvg_engulfing",
        lambda: _target_evidence_entries(
            getattr(workspace, "fvg_engulfing_result", None), builder, "FVG", "fvg_engulfing"
        ),
    )
    targeting = _safe(
        builder,
        "targeting",
        lambda: _extract_targeting(getattr(workspace, "targeting_result", None), builder),
    )
    semantic = _safe(
        builder,
        "semantic_targeting",
        lambda: _extract_semantic(getattr(workspace, "semantic_targeting_result", None), builder),
    )

    as_of = None
    for candidate in (
        targeting.get("as_of") if targeting else None,
        structure.get("as_of") if structure else None,
        semantic.get("as_of") if semantic else None,
    ):
        if candidate:
            as_of = candidate
            break

    domains: dict[str, Any] = {}
    for name, block in (
        ("pressure", pressure),
        ("structure", structure),
        ("location", location),
        ("observation", observation),
        ("stabil_support", stabil),
        ("volatility", volatility),
        ("ham", ham),
        ("volume", volume),
        ("liquidity", liquidity),
        ("order_block", order_block),
        ("fvg_engulfing", fvg),
        ("targeting", targeting),
        ("semantic_targeting", semantic),
    ):
        if block is not None:
            domains[name] = block

    payload: dict[str, Any] = {
        "symbol": symbol,
        "as_of": as_of,
        "timeframes": timeframes,
        "fingerprint": fingerprint,
        "domain_status": domain_status,
        "domains": domains,
    }
    if builder.omitted:
        payload["omitted_counts"] = dict(builder.omitted)
    if builder.errors:
        payload["domain_errors"] = dict(builder.errors)

    registry = EvidenceRegistry(facts=tuple(builder.facts))
    return BriefingDigest(symbol=symbol, as_of=as_of, payload=payload, registry=registry)
