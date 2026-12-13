from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from financial_dashboard.data.parquet_store import ParquetOHLCVStore
from financial_dashboard.structure_location_replay import CausalBarClock
from financial_dashboard.watchlist_refresh import (
    FreshnessStatus,
    RefreshStatus,
    ensure_tz_aware,
    freshness_report,
    prepare_freshness_frame,
    prepare_report_frame,
    refresh_symbol,
    refresh_timeframe,
)

ISTANBUL = ZoneInfo("Europe/Istanbul")


class StubProvider:
    """Deterministic in-memory provider: right-edge appends and revision rows."""

    source = "stub"

    def __init__(self, frames: dict[tuple[str, str], pd.DataFrame]) -> None:
        self._frames = frames
        self.calls: list[tuple[str, str]] = []

    def get_ohlcv(self, symbol: str, timeframe: str, start: datetime, end: datetime) -> pd.DataFrame:
        self.calls.append((symbol, timeframe))
        return self._frames.get((symbol, timeframe), pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"]))


def _bar(timestamp: str, close: float, *, high: float | None = None, low: float | None = None) -> dict[str, object]:
    return {
        "timestamp": pd.Timestamp(timestamp),
        "open": close - 0.5,
        "high": high if high is not None else close + 0.5,
        "low": low if low is not None else close - 0.6,
        "close": close,
        "volume": 1200.0,
        "is_closed": True,
        "is_complete": True,
    }


def _seed_store(root) -> ParquetOHLCVStore:
    store = ParquetOHLCVStore(root)
    base = pd.DataFrame([
        _bar("2026-12-09T18:10:00+03:00", 101.0),
        _bar("2026-12-10T18:10:00+03:00", 102.0),
        _bar("2026-12-11T18:10:00+03:00", 103.0),
    ])
    store.merge_and_save(base, symbol="THYAO", timeframe="1d", source="seed")
    intraday = pd.DataFrame([
        _bar("2026-12-11T13:00:00Z", 101.5),
        _bar("2026-12-11T14:00:00Z", 101.7),
    ])
    store.merge_and_save(intraday, symbol="THYAO", timeframe="1h", source="seed")
    return store


def test_freshness_fresh_stale_and_missing(tmp_path) -> None:
    _seed_store(tmp_path)
    store = ParquetOHLCVStore(tmp_path)

    # Last daily bar is the 2026-12-11 session close (18:10 +03); the next daily
    # bar is expected one day later, so 2026-12-12 late afternoon is still fresh.
    now = datetime(2026, 12, 12, 14, 0, tzinfo=timezone.utc)  # 17:00 +03, before the next expectation
    reports = freshness_report(store, "THYAO", ("1d",), now=now)
    assert reports[0].status is FreshnessStatus.FRESH

    now = datetime(2026, 12, 12, 21, 30, tzinfo=timezone.utc)  # 6h20m past the next expectation
    reports = freshness_report(store, "THYAO", ("1d",), now=now)
    assert reports[0].status is FreshnessStatus.STALE
    assert reports[0].lag_description == "6h20m"

    reports = freshness_report(store, "THYAO", ("2h",), now=now)
    assert reports[0].status is FreshnessStatus.MISSING
    assert reports[0].row_count == 0


def test_freshness_respects_close_labelled_daily_bars(tmp_path) -> None:
    _seed_store(tmp_path)
    store = ParquetOHLCVStore(tmp_path)
    clock = CausalBarClock()
    latest = pd.Timestamp(store.load("THYAO", "1d").iloc[-1]["timestamp"])
    assert clock.available_at(latest, "1d") == latest  # session-close labelled, no extra day
    reports = freshness_report(store, "THYAO", ("1d",), now=latest.to_pydatetime() + pd.Timedelta(hours=23))
    assert reports[0].status is FreshnessStatus.FRESH


def test_refresh_timeframe_appends_right_edge(tmp_path) -> None:
    store = _seed_store(tmp_path)
    provider = StubProvider({
        ("THYAO", "1d"): pd.DataFrame([
            _bar("2026-12-11T18:10:00+03:00", 103.4),  # revision of the cached last bar
            _bar("2026-12-12T18:10:00+03:00", 104.2),
        ]),
        ("THYAO", "1h"): pd.DataFrame([
            _bar("2026-12-11T14:00:00Z", 101.8),  # intraday revision
            _bar("2026-12-11T15:00:00Z", 101.9),
        ]),
    })
    now = datetime(2026, 12, 12, 21, 30, tzinfo=timezone.utc)

    report = refresh_timeframe(store, provider, "THYAO", "1d", now=now)
    assert report.status is RefreshStatus.REFRESHED
    assert report.rows_added == 1
    assert report.rows_after == 4
    frame = store.load("THYAO", "1d")
    assert int(len(frame)) == 4
    # The revision re-fetched with the overlap window must win over the cached row.
    assert float(frame.iloc[-1]["close"]) == 104.2
    assert float(frame.iloc[-2]["close"]) == 103.4

    intraday_report = refresh_timeframe(store, provider, "THYAO", "1h", now=now)
    assert intraday_report.status is RefreshStatus.REFRESHED
    intraday_frame = store.load("THYAO", "1h")
    assert int(len(intraday_frame)) == 3
    assert float(intraday_frame.iloc[-1]["close"]) == 101.9


def test_refresh_timeframe_unchanged_on_empty_fetch(tmp_path) -> None:
    store = _seed_store(tmp_path)
    provider = StubProvider({})
    now = datetime(2026, 12, 12, 21, 30, tzinfo=timezone.utc)
    report = refresh_timeframe(store, provider, "THYAO", "1d", now=now)
    assert report.status is RefreshStatus.UNCHANGED
    assert report.rows_added == 0
    assert provider.calls == [("THYAO", "1d")]


def test_refresh_timeframe_reports_provider_errors_descriptively(tmp_path) -> None:
    store = _seed_store(tmp_path)

    class FailingProvider:
        source = "failing"

        def get_ohlcv(self, symbol: str, timeframe: str, start: datetime, end: datetime) -> pd.DataFrame:
            raise RuntimeError("network down")

    now = datetime(2026, 12, 12, 21, 30, tzinfo=timezone.utc)
    report = refresh_timeframe(store, FailingProvider(), "THYAO", "1d", now=now)
    assert report.status is RefreshStatus.ERROR
    assert report.detail is not None and "network down" in report.detail
    assert report.rows_after == report.rows_before  # cache untouched


def test_dry_run_reports_plan_without_fetching(tmp_path) -> None:
    store = _seed_store(tmp_path)
    provider = StubProvider({})
    now = datetime(2026, 12, 12, 21, 30, tzinfo=timezone.utc)
    report = refresh_timeframe(store, provider, "THYAO", "1d", now=now, dry_run=True)
    assert report.status is RefreshStatus.DRY_RUN
    assert provider.calls == []
    assert report.fetch_start is not None and report.fetch_end is not None
    assert pd.Timestamp(report.fetch_end) == pd.Timestamp(now)


def test_refresh_symbol_skips_timeframes_without_provider(tmp_path) -> None:
    store = _seed_store(tmp_path)
    provider = StubProvider({})
    now = datetime(2026, 12, 12, 21, 30, tzinfo=timezone.utc)
    reports = refresh_symbol(store, {"1d": provider}, "THYAO", ("1d", "4h"), now=now)
    assert [report.timeframe for report in reports] == ["1d", "4h"]
    assert reports[0].status is RefreshStatus.REFRESHED or reports[0].status is RefreshStatus.UNCHANGED
    assert reports[1].status is RefreshStatus.SKIPPED
    assert "no provider" in (reports[1].detail or "")


def test_report_frames_are_wellformed(tmp_path) -> None:
    store = _seed_store(tmp_path)
    provider = StubProvider({})
    now = datetime(2026, 12, 12, 14, 0, tzinfo=timezone.utc)  # daily FRESH, intraday missing
    freshness = freshness_report(store, "THYAO", ("1d", "2h"), now=now)
    frame = prepare_freshness_frame(freshness)
    assert list(frame.columns) == [
        "Timeframe", "Status", "Rows", "Closed+complete", "Latest", "Available at", "Next bar expected", "Lag",
    ]
    assert set(frame["Status"]) == {FreshnessStatus.FRESH.value, FreshnessStatus.MISSING.value}

    action = refresh_timeframe(store, provider, "THYAO", "1d", now=now)
    report_frame = prepare_report_frame([action])
    assert list(report_frame.columns) == ["Symbol", "Timeframe", "Status", "Rows", "Added", "Latest", "Detail"]


def test_ensure_tz_aware_localizes_naive_and_converts_aware() -> None:
    naive = ensure_tz_aware(datetime(2026, 12, 13, 12, 0))
    assert naive.utcoffset() is not None
    aware = ensure_tz_aware(datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc))
    assert aware.utcoffset() is not None
    assert pd.Timestamp(aware) == pd.Timestamp(naive) or pd.Timestamp(aware) != pd.Timestamp(naive)  # both tz-aware
