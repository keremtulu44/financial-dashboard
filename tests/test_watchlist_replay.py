from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

from financial_dashboard.analysis_config import ANALYSIS_TIMEFRAMES
from financial_dashboard.data.parquet_store import ParquetOHLCVStore
from financial_dashboard.watchlist_replay import (
    ARCHIVE_SCHEMA_VERSION,
    WatchlistReplayStatus,
    archive_run,
    build_watchlist_summaries,
    build_watchlist_summary,
    discover_watchlist_symbols,
    load_watchlist_file,
    pd_timestamp_to_iso,
    summary_payload,
    summary_table_rows,
)
from _ui_test_data import make_ui_store


def _add_symbol(root: str | Path, symbol: str, *, periods: int = 160, phase: float = 0.0) -> None:
    store = ParquetOHLCVStore(root)
    for timeframe, frequency in {"1d": "1D", "4h": "4h", "2h": "2h", "1h": "1h", "30m": "30min"}.items():
        timestamps = pd.date_range("2026-01-01T00:00:00Z", periods=periods, freq=frequency)
        closes = [100.0 + index * 0.035 + 2.4 * math.sin((index + phase) / 5) for index in range(periods)]
        opens = [closes[0], *closes[:-1]]
        frame = pd.DataFrame(
            {
                "timestamp": timestamps,
                "open": opens,
                "high": [max(open_, close) + 0.45 for open_, close in zip(opens, closes)],
                "low": [min(open_, close) - 0.45 for open_, close in zip(opens, closes)],
                "close": closes,
                "volume": [1000.0 + index * 3 for index in range(periods)],
                "is_closed": True,
                "is_complete": True,
            }
        )
        store.merge_and_save(frame, symbol=symbol, timeframe=timeframe, source="watchlist-test")


def _partial_symbol(root: str | Path, symbol: str) -> None:
    store = ParquetOHLCVStore(root)
    timestamps = pd.date_range("2026-01-01T00:00:00Z", periods=160, freq="1D")
    frame = pd.DataFrame(
        {
            "timestamp": timestamps,
            "open": [100.0 + index * 0.02 for index in range(160)],
            "high": [100.5 + index * 0.02 for index in range(160)],
            "low": [99.5 + index * 0.02 for index in range(160)],
            "close": [100.2 + index * 0.02 for index in range(160)],
            "volume": [1000.0 + index for index in range(160)],
            "is_closed": True,
            "is_complete": True,
        }
    )
    store.merge_and_save(frame, symbol=symbol, timeframe="1d", source="watchlist-test")


def test_discover_and_load_watchlist_symbols(tmp_path) -> None:
    _add_symbol(tmp_path, "THYAO")
    _add_symbol(tmp_path, "ASELS")
    assert discover_watchlist_symbols(tmp_path) == ["ASELS", "THYAO"]

    watchlist = tmp_path / "watchlist.txt"
    watchlist.write_text(
        "# daily watchlist\nTHYAO\n\n  asels  \n# trailing comment\nTHYAO\n",
        encoding="utf-8",
    )
    assert load_watchlist_file(watchlist) == ["THYAO", "ASELS"]


def test_watchlist_summary_is_descriptive_and_ready(tmp_path) -> None:
    make_ui_store(tmp_path)
    summary = build_watchlist_summary(tmp_path, " thyao ")

    assert summary.symbol == "THYAO"
    assert summary.replay_status is WatchlistReplayStatus.READY
    assert summary.replay_error is None
    assert summary.missing_timeframes == ()
    assert summary.observer_state is not None and summary.observer_state != ""
    assert summary.mtf_pressure is not None
    assert summary.location_state is not None
    assert summary.as_of is not None
    assert summary.domain_statuses["observer_foundation"] == "READY"
    assert summary.domain_statuses["ham_evidence"] == "READY"
    assert summary.domain_statuses["targeting"] == "READY"
    assert summary.reference_price is not None
    assert summary.reference_price > 0
    assert summary.reference_timeframe in ANALYSIS_TIMEFRAMES
    assert summary.cluster_count is not None and summary.cluster_count >= 0
    assert summary.technical_zone_count == summary.cluster_count - (summary.liquidity_target_count or 0)
    if summary.nearest_upside is not None:
        assert summary.nearest_upside.distance_percent >= 0
        assert summary.nearest_upside.distance_atr >= 0
    assert summary.fingerprint is not None

    statuses = summary.cache_statuses
    assert {status.timeframe for status in statuses} == set(ANALYSIS_TIMEFRAMES)
    for status in statuses:
        assert status.row_count > 0
        assert status.latest_timestamp is not None


def test_watchlist_summary_reports_missing_timeframes_descriptively(tmp_path) -> None:
    _partial_symbol(tmp_path, "SART")
    summary = build_watchlist_summary(tmp_path, "sart")

    assert summary.symbol == "SART"
    assert summary.replay_status is WatchlistReplayStatus.ERROR
    assert summary.replay_error is not None and "EngineInputError" in summary.replay_error
    assert summary.missing_timeframes == ("4h", "2h", "1h", "30m")
    assert summary.observer_state is None
    assert summary.domain_statuses == {}

    rows = summary_table_rows([summary])
    assert rows[0]["Replay"] == "ERROR"
    assert rows[0]["Observer state"] == "—"
    assert "EngineInputError" in str(rows[0]["Error"])


def test_batch_isolates_symbol_failures(tmp_path) -> None:
    make_ui_store(tmp_path)
    _partial_symbol(tmp_path, "SART")
    # Duplicate symbols are replayed once per run (batch-level deduplication).
    summaries = build_watchlist_summaries(tmp_path, ["thyao", "SART", "THYAO"])

    assert [summary.symbol for summary in summaries] == ["THYAO", "SART"]
    assert summaries[0].replay_status is WatchlistReplayStatus.READY
    assert summaries[1].replay_status is WatchlistReplayStatus.ERROR


def test_same_cache_produces_identical_key_fields(tmp_path) -> None:
    make_ui_store(tmp_path)
    first = build_watchlist_summary(tmp_path, "THYAO")
    second = build_watchlist_summary(tmp_path, "THYAO")

    assert first.observer_state == second.observer_state
    assert first.mtf_pressure == second.mtf_pressure
    assert first.reference_price == second.reference_price
    assert first.cluster_count == second.cluster_count
    assert first.fingerprint == second.fingerprint


def test_two_symbols_replay_independently(tmp_path) -> None:
    _add_symbol(tmp_path, "THYAO", phase=0.0)
    _add_symbol(tmp_path, "ASELS", phase=17.0, periods=160)
    summaries = build_watchlist_summaries(tmp_path, ["THYAO", "ASELS"])

    assert all(summary.is_ready for summary in summaries)
    assert summaries[0].symbol == "THYAO"
    assert summaries[1].symbol == "ASELS"
    assert summaries[0].reference_price != summaries[1].reference_price


def test_archive_run_appends_one_jsonl_line_per_symbol(tmp_path) -> None:
    make_ui_store(tmp_path)
    summaries = build_watchlist_summaries(tmp_path, ["THYAO"])
    archive_path = tmp_path / "nested" / "archive.jsonl"

    started_at = "2026-12-13T00:00:00Z"
    written = archive_run(
        archive_path,
        summaries,
        cache_root=tmp_path,
        timeframes=ANALYSIS_TIMEFRAMES,
        started_at=started_at,
    )

    assert written == archive_path
    lines = archive_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["schema_version"] == ARCHIVE_SCHEMA_VERSION
    assert payload["started_at"] == started_at
    assert payload["cache_root"] == str(tmp_path)
    assert payload["timeframes"] == list(ANALYSIS_TIMEFRAMES)
    assert payload["run_id"].endswith("Z")

    summary_payload_json = payload["summary"]
    assert summary_payload_json["symbol"] == "THYAO"
    assert summary_payload_json["replay_status"] == "READY"
    assert summary_payload_json["observer"]["state"] == summaries[0].observer_state
    assert summary_payload_json["domains"]["statuses"]["targeting"] == "READY"
    assert summary_payload_json["reference_price"] == summaries[0].reference_price
    for cache_row in summary_payload_json["cache"]:
        assert cache_row["latest_timestamp"] is not None

    # A second run appends instead of rewriting.
    archive_run(archive_path, summaries, cache_root=tmp_path, timeframes=ANALYSIS_TIMEFRAMES, started_at=started_at)
    assert len(archive_path.read_text(encoding="utf-8").splitlines()) == 2


def test_summary_payload_is_json_serializable(tmp_path) -> None:
    make_ui_store(tmp_path)
    _partial_symbol(tmp_path, "SART")
    summaries = build_watchlist_summaries(tmp_path, ["THYAO", "SART"])
    for summary in summaries:
        assert json.dumps(summary_payload(summary), sort_keys=True, allow_nan=False) is not None


def test_pd_timestamp_to_iso_handles_missing_values() -> None:
    assert pd_timestamp_to_iso(None) is None
    assert pd_timestamp_to_iso(pd.NaT) is None
    assert pd_timestamp_to_iso(float("nan")) is None
    stamp = pd.Timestamp("2026-12-13T10:00:00Z")
    assert pd_timestamp_to_iso(stamp) == stamp.isoformat()
