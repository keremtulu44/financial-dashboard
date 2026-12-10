"""Brifing servisi: digest → prompt → LLM → doğrulama → günlük.

Gün sonu akışının orkestrası. Sözleşme: docs/ai_briefing_contract.md
"""

from __future__ import annotations

import os
from datetime import date as _date
from datetime import datetime
from typing import Any, Callable

from financial_dashboard.ai_briefing.digest import build_digest
from financial_dashboard.ai_briefing.journal import BriefingJournal, normalize_date, normalize_symbol
from financial_dashboard.ai_briefing.models import (
    STATUS_OK,
    STATUS_PROVIDER_ERROR,
    AuditFlag,
    BriefingDigest,
    FLAG_PROVIDER_ERROR,
)
from financial_dashboard.ai_briefing.prompt import DEFAULT_TEMPLATE, build_prompt, load_template
from financial_dashboard.ai_briefing.provider import LLMProvider, ProviderError
from financial_dashboard.ai_briefing.validator import validate_briefing

# Yaklaşık BIST-50 çekirdek listesi; kullanıcı düzenleyebilir.
DEFAULT_BIST50_SYMBOLS: tuple[str, ...] = (
    "THYAO", "GARAN", "AKBNK", "ISCTR", "YKBNK", "TUPRS", "ASELS", "EREGL",
    "BIMAS", "SAHOL", "KCHOL", "ARCLK", "PETKM", "SISE", "TTKOM", "HALKB",
    "VAKBN", "GUBRF", "KOZAL", "TOASO", "FROTO", "OYAKC", "TCELL", "ENKAI",
    "EKGYO", "PGSUS", "ALARK", "KRDMD", "DOHOL", "SOKM", "ULKER", "TAVHL",
    "ODAS", "SASA", "HEKTS", "MGROS", "BRSAN", "ENKAI", "KLGYO", "VESTL",
    "AKSEN", "ZOREN", "CEMTS", "SEKFK", "ISGYO", "AKSA", "AYDEM", "EKIZ",
)

WorkspaceFactory = Callable[[str], Any]


def default_workspace_factory(symbol: str) -> Any:
    """Varsayılan üretici: yerel parquet cache üzerinden tam workspace replay'ı."""

    from financial_dashboard.data.parquet_store import ParquetOHLCVStore
    from financial_dashboard.market_workspace import MarketAnalysisWorkspaceRunner

    cache_root = os.environ.get("FINANCIAL_DASHBOARD_CACHE") or os.path.join(os.getcwd(), "data", "cache")
    store = ParquetOHLCVStore(cache_root)
    return MarketAnalysisWorkspaceRunner(store).run(symbol=symbol)


class BriefingService:
    def __init__(
        self,
        provider: LLMProvider,
        journal: BriefingJournal | None = None,
        *,
        workspace_factory: WorkspaceFactory | None = None,
        temperature: float = 0.2,
    ) -> None:
        self.provider = provider
        self.journal = journal if journal is not None else BriefingJournal()
        self.workspace_factory = workspace_factory or default_workspace_factory
        self.temperature = temperature

    # -- üretim ---------------------------------------------------------

    def generate_from_digest(
        self,
        digest: BriefingDigest,
        *,
        day: str | _date | None = None,
        template: str = DEFAULT_TEMPLATE,
    ) -> dict[str, Any]:
        """Kanıt paketinden brifing üretir, doğrular ve günlüğe yazar."""

        date_text = normalize_date(day)
        generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
        base: dict[str, Any] = {
            "schema_version": 1,
            "symbol": normalize_symbol(digest.symbol),
            "date": date_text,
            "generated_at": generated_at,
            "template": template,
            "provider": {
                "provider_id": getattr(self.provider, "provider_id", "unknown"),
                "model": getattr(self.provider, "model", "unknown"),
            },
            "digest": digest.payload,
        }

        system_prompt, user_prompt = build_prompt(digest, template=template)
        try:
            response = self.provider.complete(
                system=system_prompt, user=user_prompt, temperature=self.temperature
            )
        except ProviderError as error:
            record = {
                **base,
                "status": STATUS_PROVIDER_ERROR,
                "briefing": None,
                "flags": [
                    AuditFlag(
                        code=FLAG_PROVIDER_ERROR,
                        field="provider",
                        detail=str(error),
                    ).to_dict()
                ],
                "raw_response": "",
            }
            self.journal.save(record)
            return record

        document = validate_briefing(response.text, digest.registry)
        record = {
            **base,
            "status": document.status if document.status != STATUS_OK else STATUS_OK,
            "briefing": document.to_dict(),
            "flags": [flag.to_dict() for flag in document.flags],
            "raw_response": response.text,
        }
        self.journal.save(record)
        return record

    def generate(
        self,
        symbol: str,
        *,
        day: str | _date | None = None,
        template: str = DEFAULT_TEMPLATE,
    ) -> dict[str, Any]:
        """Sembol için workspace replay'ından brifing üretir."""

        workspace = self.workspace_factory(symbol)
        digest = build_digest(workspace)
        return self.generate_from_digest(digest, day=day, template=template)

    def generate_many(
        self,
        symbols: list[str] | tuple[str, ...],
        *,
        day: str | _date | None = None,
        template: str = DEFAULT_TEMPLATE,
    ) -> list[dict[str, Any]]:
        # Şablon hatası toplu üretimde sembol başına değil, baştan yükselmeli.
        load_template(template)
        records: list[dict[str, Any]] = []
        for symbol in symbols:
            try:
                records.append(self.generate(symbol, day=day, template=template))
            except Exception as error:  # sembol başına izolasyon: toplu üretim durmaz
                records.append(
                    {
                        "schema_version": 1,
                        "symbol": normalize_symbol(symbol),
                        "date": normalize_date(day),
                        "status": "WORKSPACE_ERROR",
                        "error": f"{type(error).__name__}: {error}",
                    }
                )
        return records
