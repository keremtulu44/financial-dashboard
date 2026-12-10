"""Gün sonu brifing üretim CLI'ı.

Kullanım (BIST kapanışı sonrası, ~18:00):

    financial-dashboard-ai-generate --symbols THYAO,GARAN

veya:

    python -m financial_dashboard.ai_briefing.run --symbols THYAO,GARAN

Üretim için LLM sağlayıcısı ortam değişkenleriyle yapılandırılır
(docs/ai_briefing_contract.md §8).
"""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

from financial_dashboard.ai_briefing.journal import BriefingJournal
from financial_dashboard.ai_briefing.provider import load_provider_from_env
from financial_dashboard.ai_briefing.service import DEFAULT_BIST50_SYMBOLS, BriefingService

_CONFIG_HELP = (
    "LLM sağlayıcısı yapılandırılmamış. Şu ortam değişkenlerini tanımlayın: "
    "AI_BRIEFING_BASE_URL, AI_BRIEFING_API_KEY, AI_BRIEFING_MODEL "
    "(AI_BRIEFING_PROVIDER=openai_compatible varsayılanıdır; ayrıntılar: "
    "docs/ai_briefing_contract.md §8)."
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="financial-dashboard-ai-generate",
        description="Gün sonu AI brifing üretimi (salt-okunur yorum katmanı, işlem emri üretmez).",
    )
    parser.add_argument(
        "--symbols",
        default="",
        help="Virgülle ayrılmış sembol listesi (varsayılan: AI_BRIEFING_SYMBOLS veya BIST-50 çekirdeği)",
    )
    parser.add_argument("--date", default=None, help="Brifing tarihi YYYY-MM-DD (varsayılan: bugün)")
    parser.add_argument(
        "--template",
        default="gunluk_bist",
        help="Brifing şablonu: gunluk_bist (varsayılan) | risk_kontrolu | hafta_sonu",
    )
    parser.add_argument("--journal", default=None, help="Günlük kök dizini (varsayılan: storage/ai_briefings)")
    parser.add_argument("--cache", default=None, help="Parquet cache dizini (FINANCIAL_DASHBOARD_CACHE)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.cache:
        import os

        os.environ["FINANCIAL_DASHBOARD_CACHE"] = args.cache

    provider = load_provider_from_env()
    if provider is None:
        print(_CONFIG_HELP, file=sys.stderr)
        return 2

    import os

    raw_symbols = args.symbols or os.environ.get("AI_BRIEFING_SYMBOLS", "")
    symbols = [part.strip() for part in raw_symbols.split(",") if part.strip()] or list(DEFAULT_BIST50_SYMBOLS)

    journal = BriefingJournal(args.journal)
    service = BriefingService(provider, journal)

    print(f"{len(symbols)} sembol için gün sonu brifingi üretiliyor (şablon: {args.template})...")
    try:
        records = service.generate_many(symbols, day=args.date, template=args.template)
    except ValueError as error:
        print(f"Şablon hatası: {error}", file=sys.stderr)
        return 2
    for record in records:
        status = record.get("status", "?")
        symbol = record.get("symbol", "?")
        direction = "-"
        confidence = "-"
        briefing = record.get("briefing")
        if isinstance(briefing, dict):
            direction = briefing.get("direction", "-")
            confidence = briefing.get("confidence", "-")
        print(f"  {symbol:<10} {status:<18} yön={direction} güven={confidence}")
    print("Kayıtlar:", journal.root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
