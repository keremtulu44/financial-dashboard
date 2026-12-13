"""Watchlist inspection view models.

Pure adapters from ``WatchlistSymbolSummary`` rows to inspection tables and one
distance figure. They mirror the workspace view-model conventions: descriptive
text only, no derived judgement, and errors preserved as data.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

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


def target_distance_figure(summaries: list[WatchlistSymbolSummary]) -> go.Figure | None:
    """Horizontal distance bars for symbols with at least one nearest cluster.

    Bars show the descriptive percent distance of the nearest upside/downside
    target cluster per ready symbol. Symbols without clusters are omitted.
    """

    ready = [
        summary
        for summary in summaries
        if summary.is_ready and (summary.nearest_upside is not None or summary.nearest_downside is not None)
    ]
    if not ready:
        return None
    ready = list(reversed(ready))
    symbols = [summary.symbol for summary in ready]
    upside = [
        round(summary.nearest_upside.distance_percent, 2) if summary.nearest_upside is not None else None
        for summary in ready
    ]
    downside = [
        round(summary.nearest_downside.distance_percent, 2) if summary.nearest_downside is not None else None
        for summary in ready
    ]
    figure = go.Figure()
    figure.add_bar(
        y=symbols,
        x=upside,
        name="En yakın yukarı küme %",
        orientation="h",
        marker={"color": "#2ea043"},
    )
    figure.add_bar(
        y=symbols,
        x=downside,
        name="En yakın aşağı küme %",
        orientation="h",
        marker={"color": "#da3633"},
    )
    figure.update_layout(
        barmode="group",
        title={"text": "En yakın hedef kümesi mesafeleri (%) · tanımlayıcı", "x": 0.01},
        height=max(360, 26 * len(symbols) + 160),
        margin={"l": 10, "r": 10, "t": 42, "b": 10},
        template="plotly_white",
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.0, "x": 0},
    )
    figure.update_xaxes(title_text="% mesafe")
    return figure


__all__ = [
    "target_distance_figure",
    "watchlist_domain_status_frame",
    "watchlist_summary_frame",
]
