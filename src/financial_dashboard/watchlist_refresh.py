"""Watchlist cache freshness and incremental right-edge refresh.

This layer keeps the local canonical Parquet cache current so the Streamlit UI
and the watchlist batch replay keep reading fresh data. It deliberately keeps
the UI cache-read-only contract intact: refreshing is a separate CLI surface.

- freshness is judged with the same causal clock the engines use
  (``CausalBarClock``) and the physical ``BAR_DURATIONS`` contract;
- refresh fetches only a small right-edge overlap window and merges it into the
  existing cache; older rows are never deleted;
- daily bars come from Yahoo Finance (session-close labelled), intraday bars
  come from the optional tvDatafeed `live` extra;
- no decision authority is introduced here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import pandas as pd

from financial_dashboard.analysis_config import BAR_DURATIONS
from financial_dashboard.data.engine_input import prepare_engine_input
from financial_dashboard.data.parquet_store import ParquetOHLCVStore
from financial_dashboard.structure_location_replay import CausalBarClock

ISTANBUL = ZoneInfo("Europe/Istanbul")
DEFAULT_OVERLAP_BARS = 3


class FreshnessStatus(StrEnum):
    MISSING = "MISSING"
    EMPTY = "EMPTY"
    FRESH = "FRESH"
    STALE = "STALE"


class RefreshStatus(StrEnum):
    REFRESHED = "REFRESHED"
    UNCHANGED = "UNCHANGED"
    DRY_RUN = "DRY_RUN"
    ERROR = "ERROR"
    SKIPPED = "SKIPPED"


@dataclass(frozen=True, slots=True)
class TimeframeFreshness:
    timeframe: str
    row_count: int
    closed_complete_row_count: int
    latest_timestamp: str | None
    latest_available_at: str | None
    next_bar_expected_at: str | None
    status: FreshnessStatus
    lag_description: str | None


@dataclass(frozen=True, slots=True)
class RefreshActionReport:
    symbol: str
    timeframe: str
    status: RefreshStatus
    rows_before: int
    rows_after: int
    rows_added: int
    latest_before: str | None
    latest_after: str | None
    fetch_start: str | None
    fetch_end: str | None
    detail: str | None = None


class RefreshProvider(Protocol):
    """Structural provider contract matching MarketDataProvider.get_ohlcv."""

    def get_ohlcv(self, symbol: str, timeframe: str, start: datetime, end: datetime) -> pd.DataFrame:
        ...


def ensure_tz_aware(moment: datetime) -> datetime:
    stamp = pd.Timestamp(moment)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize(ISTANBUL)
    else:
        stamp = stamp.tz_convert(ISTANBUL)
    return stamp.to_pydatetime()


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _closed_complete_count(frame: pd.DataFrame) -> int:
    if frame.empty:
        return 0
    if "is_closed" in frame.columns and "is_complete" in frame.columns:
        mask = frame["is_closed"].fillna(False).astype(bool) & frame["is_complete"].fillna(False).astype(bool)
        return int(mask.sum())
    return int(len(frame))


def freshness_report(
    store: ParquetOHLCVStore,
    symbol: str,
    timeframes: tuple[str, ...],
    *,
    now: datetime,
    clock: CausalBarClock | None = None,
) -> tuple[TimeframeFreshness, ...]:
    """Judge per-timeframe cache freshness with the causal availability contract."""

    causal_clock = clock or CausalBarClock()
    now_ts = pd.Timestamp(ensure_tz_aware(now))
    rows: list[TimeframeFreshness] = []
    for timeframe in timeframes:
        duration = BAR_DURATIONS[timeframe]
        frame = store.load(symbol, timeframe)
        if frame.empty:
            exists = store.path_for(symbol, timeframe).exists()
            rows.append(TimeframeFreshness(
                timeframe=timeframe,
                row_count=0,
                closed_complete_row_count=0,
                latest_timestamp=None,
                latest_available_at=None,
                next_bar_expected_at=None,
                status=FreshnessStatus.EMPTY if exists else FreshnessStatus.MISSING,
                lag_description=None,
            ))
            continue
        latest = pd.Timestamp(frame.iloc[-1]["timestamp"])
        available_at = pd.Timestamp(causal_clock.available_at(latest, timeframe))
        next_expected = available_at + duration
        if now_ts >= next_expected:
            lag = now_ts - next_expected
            lag_text = _format_lag(lag)
            status = FreshnessStatus.STALE
        else:
            lag_text = None
            status = FreshnessStatus.FRESH
        rows.append(TimeframeFreshness(
            timeframe=timeframe,
            row_count=int(len(frame)),
            closed_complete_row_count=_closed_complete_count(frame),
            latest_timestamp=_iso(latest),
            latest_available_at=_iso(available_at),
            next_bar_expected_at=_iso(next_expected),
            status=status,
            lag_description=lag_text,
        ))
    return tuple(rows)


def _format_lag(lag: pd.Timedelta) -> str:
    total_minutes = int(lag.total_seconds() // 60)
    if total_minutes < 60:
        return f"{total_minutes}m"
    hours = total_minutes // 60
    if hours < 24:
        return f"{hours}h{total_minutes % 60:02d}m" if total_minutes % 60 else f"{hours}h"
    days = hours // 24
    return f"{days}d{hours % 24}h" if hours % 24 else f"{days}d"


def refresh_timeframe(
    store: ParquetOHLCVStore,
    provider: RefreshProvider,
    symbol: str,
    timeframe: str,
    *,
    now: datetime,
    overlap_bars: int = DEFAULT_OVERLAP_BARS,
    dry_run: bool = False,
) -> RefreshActionReport:
    """Incremental right-edge refresh for one symbol/timeframe pair.

    The fetch window starts a few bars before the cached right edge so provider
    revisions of recent rows are re-fetched; ``merge_and_save`` keeps the newest
    row per timestamp and never deletes older history.
    """

    normalized_symbol = str(symbol).strip().upper()
    now_dt = ensure_tz_aware(now)
    now_ts = pd.Timestamp(now_dt)
    duration = BAR_DURATIONS[timeframe]

    existing = store.load(normalized_symbol, timeframe)
    rows_before = int(len(existing))
    latest_before = None if existing.empty else pd.Timestamp(existing.iloc[-1]["timestamp"])

    if dry_run:
        fetch_start = None if latest_before is None else latest_before - (overlap_bars + 1) * duration
        return RefreshActionReport(
            symbol=normalized_symbol,
            timeframe=timeframe,
            status=RefreshStatus.DRY_RUN,
            rows_before=rows_before,
            rows_after=rows_before,
            rows_added=0,
            latest_before=_iso(latest_before),
            latest_after=_iso(latest_before),
            fetch_start=_iso(fetch_start),
            fetch_end=_iso(now_ts),
        )

    fetch_start = now_ts - (overlap_bars + 1) * duration if latest_before is None else latest_before - (overlap_bars + 1) * duration
    try:
        fetched = provider.get_ohlcv(normalized_symbol, timeframe, fetch_start.to_pydatetime(), now_dt)
    except Exception as error:
        return RefreshActionReport(
            symbol=normalized_symbol,
            timeframe=timeframe,
            status=RefreshStatus.ERROR,
            rows_before=rows_before,
            rows_after=rows_before,
            rows_added=0,
            latest_before=_iso(latest_before),
            latest_after=_iso(latest_before),
            fetch_start=_iso(fetch_start),
            fetch_end=_iso(now_ts),
            detail=f"{type(error).__name__}: {error}",
        )

    if fetched is None or fetched.empty:
        return RefreshActionReport(
            symbol=normalized_symbol,
            timeframe=timeframe,
            status=RefreshStatus.UNCHANGED,
            rows_before=rows_before,
            rows_after=rows_before,
            rows_added=0,
            latest_before=_iso(latest_before),
            latest_after=_iso(latest_before),
            fetch_start=_iso(fetch_start),
            fetch_end=_iso(now_ts),
        )

    merged = store.merge_and_save(
        fetched,
        symbol=normalized_symbol,
        timeframe=timeframe,
        source=str(getattr(provider, "source_name", None) or getattr(provider, "source", None) or type(provider).__name__),
    )
    latest_after = None if merged.empty else pd.Timestamp(merged.iloc[-1]["timestamp"])
    added = int(len(merged)) - rows_before
    return RefreshActionReport(
        symbol=normalized_symbol,
        timeframe=timeframe,
        status=RefreshStatus.REFRESHED if (added > 0 or (latest_after is not None and latest_before is not None and latest_after != latest_before)) else RefreshStatus.UNCHANGED,
        rows_before=rows_before,
        rows_after=int(len(merged)),
        rows_added=added,
        latest_before=_iso(latest_before),
        latest_after=_iso(latest_after),
        fetch_start=_iso(fetch_start),
        fetch_end=_iso(now_ts),
    )


def refresh_symbol(
    store: ParquetOHLCVStore,
    providers: dict[str, RefreshProvider],
    symbol: str,
    timeframes: tuple[str, ...],
    *,
    now: datetime,
    overlap_bars: int = DEFAULT_OVERLAP_BARS,
    dry_run: bool = False,
) -> tuple[RefreshActionReport, ...]:
    """Refresh every requested timeframe of one symbol with its provider."""

    reports: list[RefreshActionReport] = []
    for timeframe in timeframes:
        provider = providers.get(timeframe)
        if provider is None:
            reports.append(RefreshActionReport(
                symbol=str(symbol).strip().upper(),
                timeframe=timeframe,
                status=RefreshStatus.SKIPPED,
                rows_before=0,
                rows_after=0,
                rows_added=0,
                latest_before=None,
                latest_after=None,
                fetch_start=None,
                fetch_end=None,
                detail="no provider configured for this timeframe",
            ))
            continue
        reports.append(refresh_timeframe(
            store,
            provider,
            symbol,
            timeframe,
            now=now,
            overlap_bars=overlap_bars,
            dry_run=dry_run,
        ))
    return tuple(reports)


def prepare_report_frame(reports: list[RefreshActionReport]) -> "pd.DataFrame":
    """Compact console rows for refresh action reports."""

    rows = [
        {
            "Symbol": report.symbol,
            "Timeframe": report.timeframe,
            "Status": report.status.value,
            "Rows": f"{report.rows_before}->{report.rows_after}",
            "Added": report.rows_added,
            "Latest": report.latest_after or report.latest_before or "—",
            "Detail": report.detail or "—",
        }
        for report in reports
    ]
    return pd.DataFrame(rows, columns=("Symbol", "Timeframe", "Status", "Rows", "Added", "Latest", "Detail"))


def validate_cache_only(
    store: ParquetOHLCVStore,
    symbol: str,
    timeframes: tuple[str, ...],
    *,
    now: datetime,
) -> tuple[TimeframeFreshness, ...]:
    """Cache-only validation; never calls a provider."""

    return freshness_report(store, symbol, timeframes, now=now)


def prepare_freshness_frame(reports: tuple[TimeframeFreshness, ...] | list[TimeframeFreshness]) -> "pd.DataFrame":
    rows = [
        {
            "Timeframe": item.timeframe,
            "Status": item.status.value,
            "Rows": item.row_count,
            "Closed+complete": item.closed_complete_row_count,
            "Latest": item.latest_timestamp or "—",
            "Available at": item.latest_available_at or "—",
            "Next bar expected": item.next_bar_expected_at or "—",
            "Lag": item.lag_description or "—",
        }
        for item in reports
    ]
    return pd.DataFrame(rows, columns=("Timeframe", "Status", "Rows", "Closed+complete", "Latest", "Available at", "Next bar expected", "Lag"))


def engine_ready_row_counts(store: ParquetOHLCVStore, symbol: str, timeframe: str) -> int:
    """Closed+complete engine input count for one cached timeframe."""

    try:
        return int(len(prepare_engine_input(store.load(symbol, timeframe)).frame))
    except Exception:
        return 0


__all__ = [
    "DEFAULT_OVERLAP_BARS",
    "FreshnessStatus",
    "RefreshActionReport",
    "RefreshProvider",
    "RefreshStatus",
    "TimeframeFreshness",
    "ensure_tz_aware",
    "engine_ready_row_counts",
    "freshness_report",
    "prepare_freshness_frame",
    "prepare_report_frame",
    "refresh_symbol",
    "refresh_timeframe",
    "validate_cache_only",
]
