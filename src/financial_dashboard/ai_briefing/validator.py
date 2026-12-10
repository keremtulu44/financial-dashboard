"""Brifing doğrulayıcısı: LLM çıktısının kanıt kaydıyla karşılaştırılması.

Kurallar (docs/ai_briefing_contract.md §5):
- JSON şeması ve yön/güven alanları geçerli olmalı,
- [K:KIMLIK] atıfları yalnızca kayıtlı kimlikleri kullanabilir,
- anlatı ve plan seviyelerindeki her sayı kanıt değerleriyle eşleşmeli,
- sayısal iddia taşıyan cümlede en az bir geçerli atıf bulunmalı.

İhlaller sessizce düşürülmez; alan/cümle düzeyinde ⚠ "kaynaksız" damgalarıyla işaretlenir.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable

from financial_dashboard.ai_briefing.models import (
    DIRECTION_VIEWS,
    FLAG_INVALID_CONFIDENCE,
    FLAG_INVALID_DIRECTION,
    FLAG_INVALID_JSON,
    FLAG_PLAN_LEVEL_UNSOURCED,
    FLAG_UNCITED_NUMBER_CLAIM,
    FLAG_UNKNOWN_CITATION,
    FLAG_UNSOURCED_NUMBER,
    STATUS_FLAGGED,
    STATUS_INVALID_RESPONSE,
    STATUS_OK,
    AuditFlag,
    BriefingDocument,
    EvidenceRegistry,
)

CITATION_RE = re.compile(r"\[K:([^\]]+)\]")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+|\n+")
_NUMBER_RE = re.compile(r"(?<![\w.-])(\d{1,3}(?:[. ]\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(?![\w%])")

# Sayı çıkarımından önce maskelenen kalıplar (tarih, saat, zaman dilimi, süre vb.)
_MASK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?)?"),
    re.compile(r"\d{2}:\d{2}(?::\d{2})?"),
    re.compile(r"\b\d+[hdm]\b", re.IGNORECASE),
    re.compile(r"\[K:[^\]]+\]"),
    re.compile(r"BIST\s*-?\s*50", re.IGNORECASE),
    re.compile(r"\b\d+\s*(?:saat|mum|mumu|gün|günü|hafta|haftalık|bar|dakika|ay)\b", re.IGNORECASE),
    re.compile(r"^\s*\d{1,2}[.)]\s+", re.MULTILINE),
)

_GUARANTEE_WORDS_RE = re.compile(r"\bgüven\b", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")

_NUMBER_TOLERANCE_REL = 1e-4
_NUMBER_TOLERANCE_ABS = 0.01
_CONFIDENCE_WINDOW = 4

_PLAN_NUMBER_FIELDS: tuple[tuple[str, ...], ...] = (
    ("trade_plan", "entry_zone", "low"),
    ("trade_plan", "entry_zone", "high"),
    ("trade_plan", "stop"),
)


def _parse_number(raw: str) -> float | None:
    candidates = _number_candidates(raw)
    return candidates[0] if candidates else None


def _number_candidates(raw: str) -> list[float]:
    """Bir sayısal tokene aday sayısal okumalar üretir.

    "170.653" gibi tek gruplu üç basamaklı kalıplar BELİRSİZDİR: hem ondalık
    (170.653) hem binlik ayracı (170653) olabilir. Metinlerdeki makine
    biçimli sayılar ondalık olduğundan ondalık okuma önce denenir; kanıt
    değeriyle eşleşme her iki okumadan biriyle sağlanabilir.
    """

    text = raw.strip()
    if not text:
        return []
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", text):
        grouped = float(text.replace(".", ""))
        if text.count(".") == 1:
            return [float(text), grouped]
        return [grouped]
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        return [float(text)]
    except ValueError:
        return []


def _mask_text(text: str) -> str:
    masked = text
    for pattern in _MASK_PATTERNS:
        masked = pattern.sub(" ", masked)
    return masked


def _extract_numbers(text: str) -> list[tuple[float, ...]]:
    numbers: list[tuple[float, ...]] = []
    for match in _NUMBER_RE.finditer(_mask_text(text)):
        candidates = _number_candidates(match.group(1))
        if candidates:
            numbers.append(tuple(candidates))
    return numbers


def _matches_registry(value: float, registry_numbers: Iterable[float]) -> bool:
    for known in registry_numbers:
        if abs(value - known) <= max(_NUMBER_TOLERANCE_ABS, _NUMBER_TOLERANCE_REL * abs(known)):
            return True
    return False


def _is_allowed_extra(value: float, sentence: str) -> bool:
    """Damgalanmayan istisnalar: güven skoru bağlamı, yıl ifadeleri."""

    words = sentence.split()
    for index, word in enumerate(words):
        if _GUARANTEE_WORDS_RE.search(word):
            window = words[max(0, index - _CONFIDENCE_WINDOW) : index + _CONFIDENCE_WINDOW + 1]
            for candidate in window:
                parsed = _parse_number(re.sub(r"[^\d,.\-]", "", candidate))
                if parsed is not None and abs(parsed - value) <= _NUMBER_TOLERANCE_ABS and 0.0 <= value <= 100.0:
                    return True
    if 1900.0 <= value <= 2100.0:
        for match in _YEAR_RE.finditer(sentence):
            if abs((_parse_number(match.group(1)) or 0.0) - value) <= _NUMBER_TOLERANCE_ABS:
                return True
    return False


def _snippet(sentence: str, limit: int = 120) -> str:
    cleaned = sentence.strip()
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1] + "…"


def _split_sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT_RE.split(text) if part.strip()]


def _check_citations(
    text: str,
    *,
    field: str,
    registry: EvidenceRegistry,
    sentence: str | None,
    flags: list[AuditFlag],
) -> set[str]:
    cited = set(CITATION_RE.findall(text))
    for citation in sorted(cited):
        if registry.get(citation) is None:
            flags.append(
                AuditFlag(
                    code=FLAG_UNKNOWN_CITATION,
                    field=field,
                    detail=f"bilinmeyen kanıt kimliği: {citation}",
                    sentence=sentence,
                )
            )
    return cited


def _check_numbers_in_sentence(
    sentence: str,
    *,
    field: str,
    registry: EvidenceRegistry,
    flags: list[AuditFlag],
) -> None:
    numbers = _extract_numbers(sentence)
    if not numbers:
        return
    cited = CITATION_RE.findall(sentence)
    registry_numbers = registry.number_set()
    for candidates in numbers:
        if any(_matches_registry(value, registry_numbers) for value in candidates):
            continue
        if any(_is_allowed_extra(value, sentence) for value in candidates):
            continue
        flags.append(
            AuditFlag(
                code=FLAG_UNSOURCED_NUMBER,
                field=field,
                detail=f"kanıt kaydında karşılığı olmayan değer: {format(candidates[0], '.6g')}",
                sentence=_snippet(sentence),
            )
        )
    if not cited:
        flags.append(
            AuditFlag(
                code=FLAG_UNCITED_NUMBER_CLAIM,
                field=field,
                detail="sayısal değer taşıyan cümlede [K:...] atıfı yok",
                sentence=_snippet(sentence),
            )
        )


def _check_narrative(
    text: str,
    *,
    field: str,
    registry: EvidenceRegistry,
    flags: list[AuditFlag],
) -> None:
    if not text:
        return
    for sentence in _split_sentences(text):
        _check_citations(sentence, field=field, registry=registry, sentence=_snippet(sentence), flags=flags)
        _check_numbers_in_sentence(sentence, field=field, registry=registry, flags=flags)


def _dig(data: dict[str, Any], path: tuple[str, ...]) -> Any:
    current: Any = data
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def _check_plan_numbers(
    data: dict[str, Any],
    *,
    registry: EvidenceRegistry,
    flags: list[AuditFlag],
) -> None:
    registry_numbers = registry.number_set()

    def check_value(path: tuple[str, ...], raw: Any) -> None:
        if isinstance(raw, bool) or raw is None:
            return
        if isinstance(raw, (int, float)):
            candidates: tuple[float, ...] = (float(raw),)
        elif isinstance(raw, str):
            candidates = tuple(_number_candidates(raw))
        else:
            return
        if not candidates:
            return
        if not any(_matches_registry(value, registry_numbers) for value in candidates):
            flags.append(
                AuditFlag(
                    code=FLAG_PLAN_LEVEL_UNSOURCED,
                    field=".".join(path),
                    detail=f"plan seviyesi kanıt değerleriyle eşleşmiyor: {format(candidates[0], '.6g')}",
                )
            )

    for path in _PLAN_NUMBER_FIELDS:
        check_value(path, _dig(data, path))

    trade_plan = data.get("trade_plan", {})
    targets = trade_plan.get("targets", []) if isinstance(trade_plan, dict) else []
    if isinstance(targets, list):
        for index, target in enumerate(targets):
            if not isinstance(target, dict):
                continue
            check_value(("trade_plan", f"targets[{index}]", "price"), target.get("price"))
            basis = target.get("basis_evidence", "")
            if isinstance(basis, str) and basis:
                _check_citations(
                    basis,
                    field=f"trade_plan.targets[{index}].basis_evidence",
                    registry=registry,
                    sentence=None,
                    flags=flags,
                )


def extract_json_block(text: str) -> dict[str, Any] | None:
    """Yanıttan JSON nesnesini çıkarır; ```json bloğunu ve ham JSON'u destekler."""

    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL | re.IGNORECASE)
    candidates: list[str] = []
    if fenced:
        candidates.append(fenced.group(1))
    stripped = text.strip()
    candidates.append(stripped)
    start = stripped.find("{")
    end = stripped.rfind("}")
    if 0 <= start < end:
        candidates.append(stripped[start : end + 1])
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def validate_briefing(response_text: str, registry: EvidenceRegistry) -> BriefingDocument:
    """LLM yanıtını doğrular; ihlalleri ⚠ bayraklarıyla işaretleyerek doküman üretir."""

    flags: list[AuditFlag] = []
    data = extract_json_block(response_text)
    if data is None:
        flags.append(
            AuditFlag(
                code=FLAG_INVALID_JSON,
                field="response",
                detail="yanıt geçerli bir JSON nesnesi olarak çözümlenemedi",
            )
        )
        return BriefingDocument(
            summary=response_text.strip(),
            direction="NEUTRAL",
            confidence=None,
            confidence_note="",
            trade_plan={},
            key_risks=[],
            evidence_gaps=[],
            cited_evidence_ids=[],
            flags=tuple(flags),
            status=STATUS_INVALID_RESPONSE,
            raw_response=response_text,
        )

    summary = str(data.get("summary", ""))
    confidence_note = str(data.get("confidence_note", ""))
    trade_plan = data.get("trade_plan") if isinstance(data.get("trade_plan"), dict) else {}
    key_risks_raw = data.get("key_risks") if isinstance(data.get("key_risks"), list) else []
    evidence_gaps = [str(item) for item in (data.get("evidence_gaps") or []) if str(item).strip()]
    cited_ids = [str(item) for item in (data.get("cited_evidence_ids") or [])]

    direction_raw = str(data.get("direction", "")).strip().upper()
    direction = direction_raw if direction_raw in DIRECTION_VIEWS else "NEUTRAL"
    if direction_raw not in DIRECTION_VIEWS:
        flags.append(
            AuditFlag(
                code=FLAG_INVALID_DIRECTION,
                field="direction",
                detail=f"geçersiz yön değeri: {direction_raw or 'boş'} (NEUTRAL kabul edildi)",
            )
        )

    confidence_raw = data.get("confidence")
    confidence: float | None
    if isinstance(confidence_raw, bool) or not isinstance(confidence_raw, (int, float)):
        confidence = None
        flags.append(
            AuditFlag(
                code=FLAG_INVALID_CONFIDENCE,
                field="confidence",
                detail="confidence alanı sayısal değil",
            )
        )
    elif not 0.0 <= float(confidence_raw) <= 100.0:
        confidence = float(confidence_raw)
        flags.append(
            AuditFlag(
                code=FLAG_INVALID_CONFIDENCE,
                field="confidence",
                detail=f"confidence 0-100 aralığında değil: {confidence_raw}",
            )
        )
    else:
        confidence = float(confidence_raw)

    # Anlatı alanları: cümle düzeyinde atıf + sayı denetimi
    _check_narrative(summary, field="summary", registry=registry, flags=flags)
    _check_narrative(confidence_note, field="confidence_note", registry=registry, flags=flags)
    if isinstance(trade_plan, dict):
        _check_narrative(str(trade_plan.get("note", "")), field="trade_plan.note", registry=registry, flags=flags)
        _check_narrative(
            str(trade_plan.get("invalidation", "")),
            field="trade_plan.invalidation",
            registry=registry,
            flags=flags,
        )
    key_risks: list[dict[str, str]] = []
    for index, risk in enumerate(key_risks_raw[:4]):
        if not isinstance(risk, dict):
            continue
        risk_text = str(risk.get("text", ""))
        key_risks.append({"text": risk_text, "evidence": str(risk.get("evidence", ""))})
        _check_narrative(risk_text, field=f"key_risks[{index}].text", registry=registry, flags=flags)
        evidence_field = str(risk.get("evidence", ""))
        if evidence_field:
            _check_citations(
                evidence_field,
                field=f"key_risks[{index}].evidence",
                registry=registry,
                sentence=None,
                flags=flags,
            )
    for index, gap in enumerate(evidence_gaps[:4]):
        _check_narrative(gap, field=f"evidence_gaps[{index}]", registry=registry, flags=flags)

    _check_plan_numbers(data, registry=registry, flags=flags)

    for citation in cited_ids:
        if registry.get(citation) is None:
            flags.append(
                AuditFlag(
                    code=FLAG_UNKNOWN_CITATION,
                    field="cited_evidence_ids",
                    detail=f"bilinmeyen kanıt kimliği: {citation}",
                )
            )

    status = STATUS_FLAGGED if flags else STATUS_OK
    return BriefingDocument(
        summary=summary,
        direction=direction,
        confidence=confidence,
        confidence_note=confidence_note,
        trade_plan=dict(trade_plan),
        key_risks=key_risks,
        evidence_gaps=evidence_gaps[:4],
        cited_evidence_ids=cited_ids,
        flags=tuple(flags),
        status=status,
        raw_response=response_text,
    )
