"""Tarama hunisi: veri → domainler → anlamlılık süzgeci → seçilenlere AI.

Akış (kullanıcınım istediği huni):
1. `refresh_fn` varsa tüm sembollerin mumları TEK SEFERDE tazelenir
   (Yahoo `1d` + tvDatafeed `15m` → 30m/1h/2h/4h/1d resample).
2. Her sembolde deterministik workspace replay'ı + digest çıkarımı.
3. Anlamlılık süzgeci (`significance.evaluate_digest`) her sembolü puanlar.
4. En yüksek puanlı `top_k` sembol (min_score üstü) AI brifingine girer;
   kalanlara LLM çağrısı YAPILMAZ (kota korunur).
5. Tarama raporu `scan.json` olarak günlüğe yazılır; panelde seçim
   gerekçeleriyle gösterilir.

Sözleşme: docs/ai_briefing_contract.md §9
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable

from financial_dashboard.ai_briefing.digest import build_digest
from financial_dashboard.ai_briefing.journal import BriefingJournal, normalize_date, normalize_symbol
from financial_dashboard.ai_briefing.models import BriefingDigest
from financial_dashboard.ai_briefing.prompt import DEFAULT_TEMPLATE
from financial_dashboard.ai_briefing.significance import (
    DEFAULT_MIN_SCORE,
    DEFAULT_TOP_K,
    evaluate_digest,
)
from financial_dashboard.ai_briefing.service import BriefingService

RefreshFn = Callable[[str], Any]

STATUS_SELECTED = "SELECTED"
STATUS_BELOW_THRESHOLD = "BELOW_THRESHOLD"
STATUS_OUT_OF_TOP_K = "OUT_OF_TOP_K"
STATUS_WORKSPACE_ERROR = "WORKSPACE_ERROR"


def build_refresh_fn(cache_root: str | None = None) -> RefreshFn:
    """Mum tazeleme fonksiyonu: Yahoo `1d` + tvDatafeed `15m` (varsa).

    Tek çağrıda iki kaynaktan veri çeker; hatalar sembol başına izole edilir
    ve not olarak rapora yazılır. Ağ yoksa tarama mevcut cache ile devam eder.
    """

    def refresh(symbol: str) -> list[str]:
        from financial_dashboard.data.parquet_store import ParquetOHLCVStore
        from financial_dashboard.data.pipeline import MarketDataPipeline

        notes: list[str] = []
        store = ParquetOHLCVStore(cache_root) if cache_root else ParquetOHLCVStore("data/cache")
        end = datetime.now()

        try:
            from financial_dashboard.data.yahoo_finance_provider import YahooFinanceDailyProvider

            pipeline = MarketDataPipeline(YahooFinanceDailyProvider(), store)
            pipeline.refresh(
                symbol=symbol,
                base_timeframe="1d",
                start=end - timedelta(days=365),
                end=end,
            )
            notes.append("1d:yahoo")
        except Exception as error:  # sembol başına izolasyon
            notes.append(f"1d:hata({type(error).__name__})")

        try:
            from financial_dashboard.data.tvdatafeed_provider import TvDatafeedProvider

            pipeline = MarketDataPipeline(TvDatafeedProvider(exchange="BIST", max_bars=5000), store)
            pipeline.refresh_bist_15m_incremental(
                symbol=symbol,
                requested_start=end - timedelta(days=45),
                end=end,
            )
            notes.append("intraday:tvdatafeed(15m→30m/1h/2h/4h/1d)")
        except ImportError:
            notes.append("intraday:atlandı(tvdatafeed yüklü değil)")
        except Exception as error:
            notes.append(f"intraday:hata({type(error).__name__})")

        return notes

    return refresh


def run_scan(
    service: BriefingService,
    symbols: list[str] | tuple[str, ...],
    *,
    day: str | Any | None = None,
    template: str = DEFAULT_TEMPLATE,
    min_score: float = DEFAULT_MIN_SCORE,
    top_k: int = DEFAULT_TOP_K,
    refresh_fn: RefreshFn | None = None,
    reference_time: datetime | None = None,
) -> dict[str, Any]:
    """Tarama hunisini çalıştırır, seçilenlere brifing üretir ve raporu kaydeder."""

    date_text = normalize_date(day)
    normalized = [normalize_symbol(symbol) for symbol in symbols]
    top_k = max(1, int(top_k))
    min_score = float(min_score)

    refresh_notes: dict[str, list[str]] = {}
    if refresh_fn is not None:
        for symbol in normalized:
            try:
                refresh_notes[symbol] = list(refresh_fn(symbol) or [])
            except Exception as error:
                refresh_notes[symbol] = [f"hata({type(error).__name__}: {error})"]

    evaluations: list[dict[str, Any]] = []
    digests: dict[str, BriefingDigest] = {}
    for symbol in normalized:
        try:
            workspace = service.workspace_factory(symbol)
            digest = build_digest(workspace)
        except Exception as error:
            evaluations.append(
                {
                    "symbol": symbol,
                    "score": 0.0,
                    "status": STATUS_WORKSPACE_ERROR,
                    "error": f"{type(error).__name__}: {error}",
                    "reasons": [],
                    "components": {},
                }
            )
            continue
        result = evaluate_digest(digest, reference_time=reference_time)
        digests[symbol] = digest
        evaluations.append(
            {
                "symbol": symbol,
                "score": result.score,
                "status": "EVALUATED",
                "reasons": list(result.reasons),
                "components": dict(result.components),
                "has_price": result.has_price,
            }
        )

    candidates = sorted(
        (item for item in evaluations if item["status"] == "EVALUATED" and item["score"] >= min_score),
        key=lambda item: (-item["score"], item["symbol"]),
    )
    selected_symbols = [item["symbol"] for item in candidates[:top_k]]
    selected_set = set(selected_symbols)

    for item in evaluations:
        if item["status"] != "EVALUATED":
            continue
        if item["symbol"] in selected_set:
            item["status"] = STATUS_SELECTED
        elif item["score"] < min_score:
            item["status"] = STATUS_BELOW_THRESHOLD
        else:
            item["status"] = STATUS_OUT_OF_TOP_K

    # Seçilenlere AI brifingi — tarama gerekçesi bağlam olarak eklenir.
    for item in evaluations:
        if item["status"] != STATUS_SELECTED:
            continue
        digest = digests[item["symbol"]]
        enriched_payload = dict(digest.payload)
        enriched_payload["scan"] = {"score": item["score"], "reasons": item["reasons"]}
        enriched = BriefingDigest(
            symbol=digest.symbol,
            as_of=digest.as_of,
            payload=enriched_payload,
            registry=digest.registry,
        )
        try:
            record = service.generate_from_digest(enriched, day=date_text, template=template)
            item["briefing_status"] = record.get("status")
        except Exception as error:
            item["briefing_status"] = f"HATA({type(error).__name__})"
            item["error"] = str(error)

    report: dict[str, Any] = {
        "schema_version": 1,
        "date": date_text,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "template": template,
        "min_score": min_score,
        "top_k": top_k,
        "refresh_notes": refresh_notes,
        "symbols": evaluations,
        "selected": selected_symbols,
    }
    journal: BriefingJournal = service.journal
    journal.save_scan(report)
    return report
