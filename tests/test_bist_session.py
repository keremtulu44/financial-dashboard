from datetime import date, time

import pandas as pd

from financial_dashboard.data.bist_session import (
    BistEquitySession,
    filter_bist_session,
    resample_bist,
    resample_bist_5m,
)
from financial_dashboard.data.schema import canonicalize_ohlcv


def _canonical_intraday(start: str, periods: int, minutes: int) -> pd.DataFrame:
    ts = pd.date_range(start, periods=periods, freq=f"{minutes}min", tz="Europe/Istanbul")
    raw = pd.DataFrame(
        {
            "timestamp": ts,
            "open": [100.0 + i for i in range(periods)],
            "high": [101.0 + i for i in range(periods)],
            "low": [99.0 + i for i in range(periods)],
            "close": [100.5 + i for i in range(periods)],
            "volume": [10.0] * periods,
        }
    )
    return canonicalize_ohlcv(
        raw,
        symbol="THYAO",
        timeframe=f"{minutes}m",
        source="fixture",
    )


def _canonical_5m(start: str, periods: int) -> pd.DataFrame:
    return _canonical_intraday(start, periods, 5)


def _canonical_15m(start: str, periods: int) -> pd.DataFrame:
    return _canonical_intraday(start, periods, 15)


def test_filter_bist_session_keeps_only_regular_continuous_window() -> None:
    raw = _canonical_5m("2026-08-19 09:50", 100)
    result = filter_bist_session(raw)

    assert result.iloc[0]["timestamp"].strftime("%H:%M") == "10:00"
    # A bar stamped 17:55 covers 17:55-18:00 and is inside a session closing at
    # 18:00. A bar stamped 18:00 covers 18:00-18:05 and is not, so it is excluded.
    assert result.iloc[-1]["timestamp"].strftime("%H:%M") == "17:55"
    assert len(result) == 96


def test_regular_day_resamples_expected_buckets_from_5m() -> None:
    base = _canonical_5m("2026-08-19 10:00", 96)

    expected = {
        "15m": (32, 3),
        "30m": (16, 6),
        "1h": (8, 12),
        "2h": (4, 24),
        "4h": (2, 48),
        "1d": (1, 96),
    }
    for timeframe, (rows, source_count) in expected.items():
        result = resample_bist_5m(base, timeframe)
        assert len(result) == rows
        assert set(result["source_count"]) == {source_count}
        assert set(result["expected_source_count"]) == {source_count}
        assert result["is_complete"].all()
        assert result["timestamp"].iloc[0].strftime("%H:%M") == "10:00"


def test_regular_day_resamples_expected_buckets_from_15m() -> None:
    base = _canonical_15m("2026-08-19 10:00", 32)

    expected = {
        "30m": (16, 2),
        "1h": (8, 4),
        "2h": (4, 8),
        "4h": (2, 16),
        "1d": (1, 32),
    }
    for timeframe, (rows, source_count) in expected.items():
        result = resample_bist(
            base,
            timeframe,
            base_timeframe="15m",
        )
        assert len(result) == rows
        assert set(result["source_count"]) == {source_count}
        assert set(result["expected_source_count"]) == {source_count}
        assert result["is_complete"].all()
        assert result["timestamp"].iloc[0].strftime("%H:%M") == "10:00"


def test_missing_source_bar_marks_only_affected_bucket_incomplete() -> None:
    base = _canonical_5m("2026-08-19 10:00", 96)
    missing_ts = pd.Timestamp("2026-08-19 10:25", tz="Europe/Istanbul")
    base = base[base["timestamp"] != missing_ts].reset_index(drop=True)

    result = resample_bist_5m(base, "30m")

    assert result.iloc[0]["source_count"] == 5
    assert result.iloc[0]["expected_source_count"] == 6
    assert not bool(result.iloc[0]["is_complete"])
    assert result.iloc[1:]["is_complete"].all()


def test_missing_15m_source_bar_marks_affected_one_hour_bucket_incomplete() -> None:
    base = _canonical_15m("2026-08-19 10:00", 32)
    missing_ts = pd.Timestamp("2026-08-19 10:30", tz="Europe/Istanbul")
    base = base[base["timestamp"] != missing_ts].reset_index(drop=True)

    result = resample_bist(base, "1h", base_timeframe="15m")

    assert result.iloc[0]["source_count"] == 3
    assert result.iloc[0]["expected_source_count"] == 4
    assert not bool(result.iloc[0]["is_complete"])
    assert result.iloc[1:]["is_complete"].all()


def test_half_day_override_allows_short_final_bucket_when_complete_for_session() -> None:
    session = BistEquitySession(close_overrides={date(2026, 8, 19): time(13, 0)})
    base = _canonical_5m("2026-08-19 10:00", 36)

    result = resample_bist_5m(base, "4h", session=session)

    assert len(result) == 1
    assert result.iloc[0]["source_count"] == 36
    assert result.iloc[0]["expected_source_count"] == 36
    assert bool(result.iloc[0]["is_complete"])


def test_closed_date_is_excluded_without_changing_resample_math() -> None:
    session = BistEquitySession(closed_dates=frozenset({date(2026, 8, 19)}))
    base = _canonical_5m("2026-08-19 10:00", 96)

    result = resample_bist_5m(base, "1h", session=session)

    assert result.empty


def test_filter_bist_session_keeps_daily_bars() -> None:
    """A daily bar spans the session; comparing its clock to the intraday window
    would drop the entire daily series without raising.

    Measured on the imported archive before the fix: 503 daily bars -> 0 bars.
    """
    dates = pd.date_range("2026-08-17", periods=5, freq="1D", tz="Europe/Istanbul")
    daily = pd.DataFrame(
        {
            "timestamp": dates,
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.5,
            "volume": 1_000_000.0,
            "symbol": "TEST",
            "timeframe": "1d",
            "is_closed": True,
            "is_complete": True,
            "source": "test",
        },
    )

    result = filter_bist_session(daily)

    assert len(result) == 5
    assert str(result.iloc[0]["timestamp"].strftime("%H:%M")) == "00:00"


def test_filter_bist_session_still_drops_closed_dates_for_daily_bars() -> None:
    dates = pd.date_range("2026-08-17", periods=5, freq="1D", tz="Europe/Istanbul")
    daily = pd.DataFrame(
        {
            "timestamp": dates,
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.5,
            "volume": 1_000_000.0,
            "symbol": "TEST",
            "timeframe": "1d",
            "is_closed": True,
            "is_complete": True,
            "source": "test",
        },
    )
    session = BistEquitySession(closed_dates=frozenset({dates[1].date()}))

    result = filter_bist_session(daily, session)

    assert len(result) == 4
    assert dates[1].date() not in set(result["timestamp"].dt.date)


def test_filter_bist_session_intraday_unchanged_by_daily_rule() -> None:
    """The daily exemption must not leak into intraday frames."""
    raw = _canonical_5m("2026-08-19 09:50", 100)
    result = filter_bist_session(raw)

    # 09:50-09:55 do not trade, 10:00-10:05 ... 17:55-18:00 do: 96 bars, not 100.
    assert len(result) == 96
    assert str(result.iloc[0]["timestamp"].strftime("%H:%M")) == "10:00"


def _intraday(timeframe: str, stamps: list[str], volumes: list[float]) -> pd.DataFrame:
    # Stamps are Istanbul wall-clock, so they must be localised, not converted.
    dates = pd.to_datetime(["2026-08-19 " + stamp for stamp in stamps])
    dates = dates.tz_localize("Europe/Istanbul")
    return pd.DataFrame(
        {
            "timestamp": dates,
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.5,
            "volume": volumes,
            "symbol": "TEST",
            "timeframe": timeframe,
            "is_closed": True,
            "is_complete": True,
            "source": "test",
        },
    )


def test_pre_open_zero_volume_bar_is_dropped_as_auction() -> None:
    """Measured on the archive: the 1h bar stamped 09:30 has zero volume on 98% of
    files while 10:30 carries the day's largest. It is the pre-open auction."""
    frame = _intraday(
        "1h",
        ["09:30", "10:30", "11:30"],
        [0.0, 10_000_000.0, 4_000_000.0],
    )
    result = filter_bist_session(frame)

    assert len(result) == 2
    assert result.iloc[0]["timestamp"].strftime("%H:%M") == "10:30"


def test_pre_open_traded_bar_is_kept() -> None:
    """2h/4h bars are stamped 09:00 and that bar carries the day's largest volume.
    It traded, so it is part of the session and must survive the filter."""
    frame = _intraday(
        "2h",
        ["09:00", "11:00", "13:00", "15:00", "17:00"],
        [13_500_000.0, 6_300_000.0, 4_600_000.0, 6_700_000.0, 8_400_000.0],
    )
    result = filter_bist_session(frame)

    assert len(result) == 5
    assert result.iloc[0]["timestamp"].strftime("%H:%M") == "09:00"


def test_all_zero_volume_keeps_pre_open_bars_when_no_evidence() -> None:
    """An index has no volume anywhere, so there is no evidence either way.
    Deleting bars on a guess is the failure mode this filter must not have."""
    frame = _intraday("1h", ["09:30", "10:30", "11:30"], [0.0, 0.0, 0.0])

    assert len(filter_bist_session(frame)) == 3


def test_bar_spanning_the_open_is_not_dropped_without_volume_evidence() -> None:
    """A 1h bar stamped 09:30 covers 09:30-10:30 and therefore reaches the session.
    Without volume evidence it is kept, not guessed away."""
    frame = _intraday("1h", ["09:30", "10:30"], [5.0, 5.0])

    assert len(filter_bist_session(frame)) == 2


def test_bar_ending_before_the_open_is_dropped_without_volume_evidence() -> None:
    """A 2h bar stamped 09:00 covers 09:00-11:00 under a start convention, which
    also reaches the open -- but a 30m bar stamped 09:00 covers 09:00-09:30, which
    does not, so it cannot be inside the session."""
    frame = _intraday("30m", ["09:00", "10:00"], [5.0, 5.0])

    result = filter_bist_session(frame)

    assert len(result) == 1
    assert result.iloc[0]["timestamp"].strftime("%H:%M") == "10:00"
