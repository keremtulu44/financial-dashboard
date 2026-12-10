"""AI brifing katmanı için veri modelleri.

Bu tipler yalnızca brifing üretimi, doğrulaması ve kaydı içindir; analiz motorlarının
kendi kanıt tiplerine dokunmazlar. Sözleşme: docs/ai_briefing_contract.md
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Literal

DirectionView = Literal["LONG", "SHORT", "NEUTRAL"]
DIRECTION_VIEWS: tuple[str, ...] = ("LONG", "SHORT", "NEUTRAL")

SCHEMA_VERSION = 1

STATUS_OK = "OK"
STATUS_FLAGGED = "FLAGGED"
STATUS_INVALID_RESPONSE = "INVALID_RESPONSE"
STATUS_PROVIDER_ERROR = "PROVIDER_ERROR"

FLAG_UNKNOWN_CITATION = "bilinmeyen_atıf"
FLAG_UNSOURCED_NUMBER = "kaynaksız_değer"
FLAG_UNCITED_NUMBER_CLAIM = "atıfsız_sayısal_iddia"
FLAG_PLAN_LEVEL_UNSOURCED = "plan_seviyesi_kaynaksız"
FLAG_INVALID_DIRECTION = "geçersiz_yön"
FLAG_INVALID_CONFIDENCE = "geçersiz_güven"
FLAG_INVALID_JSON = "geçersiz_json"
FLAG_PROVIDER_ERROR = "sağlayıcı_hatası"


@dataclass(frozen=True, slots=True)
class EvidenceFact:
    """Tek bir doğrulanabilir kanıt kaydı."""

    evidence_id: str
    domain: str
    label: str
    text: str = ""
    numbers: tuple[float, ...] = ()


@dataclass(frozen=True, slots=True)
class EvidenceRegistry:
    """Digest ile birlikte üretilen, doğrulayıcının tek sayı kaynağı olan kayıt."""

    facts: tuple[EvidenceFact, ...] = ()

    def __iter__(self) -> Iterator[EvidenceFact]:
        return iter(self.facts)

    def __len__(self) -> int:
        return len(self.facts)

    def get(self, evidence_id: str) -> EvidenceFact | None:
        for fact in self.facts:
            if fact.evidence_id == evidence_id:
                return fact
        return None

    def known_ids(self) -> frozenset[str]:
        return frozenset(fact.evidence_id for fact in self.facts)

    def number_set(self) -> tuple[float, ...]:
        seen: set[float] = set()
        for fact in self.facts:
            seen.update(fact.numbers)
        return tuple(sorted(seen))

    def prompt_rows(self) -> list[dict[str, str]]:
        return [
            {
                "id": fact.evidence_id,
                "domain": fact.domain,
                "label": fact.label,
                "text": fact.text,
            }
            for fact in self.facts
        ]


@dataclass(frozen=True, slots=True)
class BriefingDigest:
    """Workspace'ten çıkarılan, prompta giren kanıt paketi."""

    symbol: str
    as_of: str | None
    payload: dict[str, Any]
    registry: EvidenceRegistry


@dataclass(frozen=True, slots=True)
class AuditFlag:
    """Doğrulayıcıdan çıkan denetim bayrağı (kullanıcıya ⚠ olarak gösterilir)."""

    code: str
    field: str
    detail: str
    sentence: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "field": self.field,
            "detail": self.detail,
            "sentence": self.sentence,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AuditFlag":
        return cls(
            code=str(data.get("code", "")),
            field=str(data.get("field", "")),
            detail=str(data.get("detail", "")),
            sentence=data.get("sentence"),
        )


@dataclass(frozen=True, slots=True)
class BriefingDocument:
    """Doğrulanmış (veya damgalanmış) brifing dokümanı."""

    summary: str
    direction: str
    confidence: float | None
    confidence_note: str
    trade_plan: dict[str, Any]
    key_risks: list[dict[str, str]]
    evidence_gaps: list[str]
    cited_evidence_ids: list[str]
    flags: tuple[AuditFlag, ...] = ()
    status: str = STATUS_OK
    raw_response: str = ""

    @property
    def is_flagged(self) -> bool:
        return bool(self.flags)

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "direction": self.direction,
            "confidence": self.confidence,
            "confidence_note": self.confidence_note,
            "trade_plan": self.trade_plan,
            "key_risks": self.key_risks,
            "evidence_gaps": self.evidence_gaps,
            "cited_evidence_ids": self.cited_evidence_ids,
            "flags": [flag.to_dict() for flag in self.flags],
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, raw_response: str = "") -> "BriefingDocument":
        flags = tuple(AuditFlag.from_dict(item) for item in data.get("flags", []))
        confidence = data.get("confidence")
        return cls(
            summary=str(data.get("summary", "")),
            direction=str(data.get("direction", "")),
            confidence=float(confidence) if isinstance(confidence, (int, float)) else None,
            confidence_note=str(data.get("confidence_note", "")),
            trade_plan=dict(data.get("trade_plan", {})),
            key_risks=[dict(item) for item in data.get("key_risks", [])],
            evidence_gaps=[str(item) for item in data.get("evidence_gaps", [])],
            cited_evidence_ids=[str(item) for item in data.get("cited_evidence_ids", [])],
            flags=flags,
            status=str(data.get("status", STATUS_OK)),
            raw_response=raw_response,
        )
