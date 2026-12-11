"""Anlamlılık süzgeci: hangi sembollerin AI'ya sorulacağına karar veren deterministik puanlama.

Fikir: LLM çağırmak pahalı (kota) ve gürültü üretir. Önce kanıt paketinden
**ölçülebilir sinyaller** puanlanır; ancak anlamlı bir kurulum (taze yapı olayı,
yönlü baskı, hedef yakınlığı, destek/hacim doğrulaması vb.) bulunan semboller
AI brifingine girer. Puanlama kural tabanlıdır, LLM kullanmaz ve tekrarlanabilir.

Sözleşme: docs/ai_briefing_contract.md §9
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from financial_dashboard.ai_briefing.models import BriefingDigest

FRESH_EVENT_DAYS = 5
PROXIMATE_ATR = 1.5
NEAR_ATR = 3.0
DEFAULT_MIN_SCORE = 45.0
DEFAULT_TOP_K = 18

_DIRECTIONAL_PRESSURE = {"BULLISH_PRESSURE", "BEARISH_PRESSURE"}
_TRANSITIONAL_PRESSURE = {
    "BULLISH_PRESSURE_WEAKENING",
    "BEARISH_PRESSURE_WEAKENING",
    "TRANSITIONAL_PRESSURE",
}
_SUPPORTED_VOLUME_RELATIONS = {"STRUCTURE_SUPPORTED"}
_CONFLICTING_VOLUME_RELATIONS = {
    "STRUCTURE_VOLUME_OPPOSED",
    "STRUCTURE_VOLUME_CONFLICT",
    "STRUCTURE_ABSORPTION_RISK",
}
_ARRIVAL_NEAR_STATES = {"APPROACHING", "AT_OBJECTIVE", "AT"}


@dataclass(frozen=True, slots=True)
class SignificanceResult:
    symbol: str
    score: float
    reasons: tuple[str, ...]
    components: dict[str, float] = field(default_factory=dict)
    has_price: bool = True

    @property
    def short_reasons(self) -> tuple[str, ...]:
        """Panelde çip olarak gösterilecek kısa etiketler."""

        labels = []
        for reason in self.reasons:
            text = reason.split("[K:")[0].strip().rstrip(".,")
            labels.append(text[:32])
        return tuple(labels)


def _parse_iso(value: Any) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    # Saat dilimi farkları çarpmayı bozmasın: karşılaştırmayı yerel duvar saatiyle yap.
    return parsed.replace(tzinfo=None)


def evaluate_digest(
    digest: BriefingDigest,
    *,
    reference_time: datetime | None = None,
    fresh_event_days: int = FRESH_EVENT_DAYS,
) -> SignificanceResult:
    """Kanıt paketini sinyal kural tabanıyla puanlar (0-100)."""

    payload = digest.payload if isinstance(digest.payload, dict) else {}
    domains = payload.get("domains") or {}
    symbol = digest.symbol

    targeting = domains.get("targeting") or {}
    if targeting.get("current_price") is None:
        return SignificanceResult(
            symbol=symbol,
            score=0.0,
            reasons=("an fiyatı yok; analiz güvenilir değil, AI çağrısı yapılmaz",),
            components={},
            has_price=False,
        )

    components: dict[str, float] = {}
    reasons: list[str] = []

    def award(name: str, points: float, reason: str) -> None:
        if points <= 0:
            return
        components[name] = components.get(name, 0.0) + float(points)
        reasons.append(reason)

    reference = reference_time or _parse_iso(payload.get("as_of")) or datetime.now()
    reference = reference.replace(tzinfo=None)
    window = timedelta(days=fresh_event_days)

    # 1) Taze yapı olayı (BOS/CHoCH) — huninin en güçlü sinyali
    events = list(domains.get("structure", {}).get("latest_external_events") or [])
    fresh: dict[str, Any] | None = None
    fresh_at: datetime | None = None
    for event in events:
        confirmed = _parse_iso(event.get("confirmed_at"))
        if confirmed is None:
            continue
        if abs((reference - confirmed).total_seconds()) <= window.total_seconds():
            if fresh_at is None or confirmed > fresh_at:
                fresh, fresh_at = event, confirmed
    if fresh is not None:
        event_type = str(fresh.get("event_type") or "yapı olayı")
        is_choch = event_type.upper() == "CHOCH"
        points = 30.0 if is_choch else 25.0
        tf = fresh.get("timeframe") or "?"
        award(
            "taze_yapi",
            points,
            f"son {fresh_event_days} günde taze yapı olayı ({event_type} {tf}) [K:{fresh.get('id')}]",
        )
        maturity = str(fresh.get("bos_maturity") or "").upper()
        if maturity in {"CONTINUATION", "TRANSITION_CONFIRMATION"}:
            award("olgun_kirilim", 10.0, f"olgunluk doğrulanmış ({maturity}) [K:{fresh.get('id')}]")

    # 2) Yönlü baskı / geçiş
    pressure = domains.get("pressure") or {}
    state = str(pressure.get("state") or "")
    if state in _DIRECTIONAL_PRESSURE:
        award("yonlu_baski", 15.0, f"yönlü baskı sürüyor ({state}) [K:PRESSURE]")
    elif state in _TRANSITIONAL_PRESSURE:
        award("baski_gecisi", 8.0, f"baskı geçiş/zayıflama evresinde ({state}) [K:PRESSURE]")

    # 3) Hedef yakınlığı (ATR normalize)
    distances = [
        float(cluster["distance_atr"])
        for cluster in targeting.get("clusters") or []
        if isinstance(cluster.get("distance_atr"), (int, float))
    ]
    if distances:
        nearest = min(distances)
        if nearest <= PROXIMATE_ATR:
            award("hedef_yakin", 20.0, f"hedef bölgesi çok yakın ({nearest:.2f} ATR) [K:TGT/atr]")
        elif nearest <= NEAR_ATR:
            award("hedef_yakin", 10.0, f"hedef bölgesi yakın ({nearest:.2f} ATR) [K:TGT/atr]")

    # 4) Aktif stabil destek
    stabil = domains.get("stabil_support") or {}
    if str(stabil.get("validity") or "") == "ACTIVE" and not stabil.get("close_below_support"):
        award("aktif_destek", 10.0, "stabil destek aktif ve altında kapanış yok [K:SUP/lifecycle]")

    # 5) Hacim doğrulaması / çatışması (bağlantılar)
    for tf, block in (domains.get("volume") or {}).items():
        for link in block.get("structure_links") or []:
            relation = str(link.get("relation") or "")
            if relation in _SUPPORTED_VOLUME_RELATIONS:
                award("hacim_dogrulama", 10.0, f"hacim yapıyı doğruluyor ({tf}) [K:{link.get('id')}]")
                break
        else:
            continue
        break
    conflict_volume = False
    for tf, block in (domains.get("volume") or {}).items():
        for link in block.get("structure_links") or []:
            if str(link.get("relation") or "") in _CONFLICTING_VOLUME_RELATIONS:
                conflict_volume = True
                award("hacim_catismasi", 8.0, f"hacim-yapı çatışması var ({tf}) [K:{link.get('id')}]")
                break
        if conflict_volume:
            break

    # 6) Volatilite erken yön geçişi
    for tf, block in (domains.get("volatility") or {}).items():
        early = str(block.get("early_state") or "NONE")
        if early.upper() not in {"", "NONE"}:
            award("volatilite_gecis", 10.0, f"erken yön geçişi sinyali ({tf}: {early}) [K:{block.get('id')}]")
            break

    # 7) Karşıt bölge çatışması (risk odağı — yine de "anlamlı"dır)
    conflicts = domains.get("location", {}).get("opposing_conflicts") or []
    if conflicts:
        award("bolge_catismasi", 8.0, f"karşıt bölge çatışması izleniyor [K:{conflicts[0].get('id')}]")

    # 8) Anlamsal hedefe yaklaşma
    arrivals = (domains.get("semantic_targeting") or {}).get("arrivals") or {}
    for side in ("upside", "downside"):
        arrival = arrivals.get(side) or {}
        if str(arrival.get("state") or "").upper() in _ARRIVAL_NEAR_STATES:
            objective_id = (domains.get("semantic_targeting") or {}).get(f"nearest_{side}_objective")
            citation = f" [K:SEM/obj/{objective_id}]" if objective_id else ""
            award("hedefe_yaklasma", 5.0, f"anlamsal hedefe yaklaşma durumu ({side}){citation}")
            break

    total = min(100.0, sum(components.values()))
    return SignificanceResult(
        symbol=symbol,
        score=round(total, 1),
        reasons=tuple(reasons),
        components=dict(components),
        has_price=True,
    )
