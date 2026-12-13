"""Watchlist inspection view models.

Pure adapters from ``WatchlistSymbolSummary`` rows to inspection tables. They
mirror the workspace view-model conventions: descriptive text only, no derived
judgement, and errors preserved as data.
"""

from __future__ import annotations

import pandas as pd

from financial_dashboard.watchlist_replay import WatchlistSymbolSummary

_SUMMARY_COLUMNS = (
    "Symbol", "Replay", "Observer state", "MTF pressure", "Recovery", "Location",
    "Reference price", "Nearest upside %", "Nearest downside %",
    "Clusters", "Liquidity targets", "Missing timeframes", "Error",
)

_DOMAIN_ORDER = (
    "observer_foundation",
    "ham_evidence",
    "volume_participation",
    "stabil_support",
    "volatility",
    "liquidity",
    "order_block",
    "fvg_engulfing",
    "targeting",
    "semantic_targeting",
)

_DOMAIN_TITLES = {
    "observer_foundation": "Observer foundation",
    "ham_evidence": "Ham evidence",
    "volume_participation": "Volume Participation",
    "stabil_support": "Stabil Support Lifecycle",
    "volatility": "Volatility / Bands / Fib",
    "liquidity": "Liquidity",
    "order_block": "Order Block",
    "fvg_engulfing": "FVG / Engulfing",
    "targeting": "Targeting",
    "semantic_targeting": "Semantic Targeting",
}


def _text(value: str | None) -> str:
    return value if value else "—"


def _number(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(float(value), digits)


def watchlist_summary_frame(summaries: list[WatchlistSymbolSummary]) -> pd.DataFrame:
    """One descriptive row per watchlist symbol summary."""

    rows = []
    for summary in summaries:
        rows.append({
            "Symbol": summary.symbol,
            "Replay": summary.replay_status.value,
            "Observer state": _text(summary.observer_state),
            "MTF pressure": _text(summary.mtf_pressure),
            "Recovery": _text(summary.recovery_evidence),
            "Location": _text(summary.location_state),
            "Reference price": _number(summary.reference_price, 4),
            "Nearest upside %": _number(
                None if summary.nearest_upside is None else summary.nearest_upside.distance_percent
            ),
            "Nearest downside %": _number(
                None if summary.nearest_downside is None else summary.nearest_downside.distance_percent
            ),
            "Clusters": summary.cluster_count,
            "Liquidity targets": summary.liquidity_target_count,
            "Missing timeframes": ",".join(summary.missing_timeframes) or "—",
            "Error": _text(summary.replay_error),
        })
    return pd.DataFrame(rows, columns=_SUMMARY_COLUMNS)


def watchlist_domain_status_frame(summary: WatchlistSymbolSummary) -> pd.DataFrame:
    """Domain health rows for one summary; observer foundation is implied READY."""

    rows = []
    for label in _DOMAIN_ORDER:
        status = summary.domain_statuses.get(label, "—")
        error = summary.domain_errors.get(label, "")
        rows.append({
            "Domain": _DOMAIN_TITLES[label],
            "Status": status,
            "Error": error,
        })
    return pd.DataFrame(rows, columns=("Domain", "Status", "Error"))


__all__ = [
    "watchlist_domain_status_frame",
    "watchlist_summary_frame",
]
