"""The archive gate must reject corrupt data and accept clean data.

`scripts/verify_ohlcv.py` is the only thing standing between a bad parquet file
and a commit that is trusted forever. An untested gate is worse than no gate:
it produces confidence without evidence. These tests pin the exact decisions.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "verify_ohlcv",
    ROOT / "scripts" / "verify_ohlcv.py",
)
assert SPEC and SPEC.loader
verify_ohlcv = importlib.util.module_from_spec(SPEC)
sys.modules["verify_ohlcv"] = verify_ohlcv
SPEC.loader.exec_module(verify_ohlcv)


def _frame(bars: int = 120, *, volume: bool = True, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100.0 + np.cumsum(rng.normal(size=bars))
    timestamps = pd.date_range("2024-01-01", periods=bars, freq="1D", tz="Europe/Istanbul")
    return pd.DataFrame(
        {
            "timestamp": timestamps,
            "open": close,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": rng.integers(100_000, 1_000_000, bars).astype(float)
            if volume
            else np.zeros(bars),
            "symbol": "TEST",
            "timeframe": "1d",
            "is_closed": True,
            "is_complete": True,
            "source": "synthetic",
        },
    )


def _run(tmp_path: Path) -> int:
    return verify_ohlcv.main(["--archive", str(tmp_path)])


def test_clean_archive_passes(tmp_path: Path) -> None:
    _frame().to_parquet(tmp_path / "TEST__1d.parquet")
    assert _run(tmp_path) == 0


def test_empty_archive_passes(tmp_path: Path) -> None:
    assert _run(tmp_path) == 0


def test_missing_directory_passes(tmp_path: Path) -> None:
    assert verify_ohlcv.main(["--archive", str(tmp_path / "absent")]) == 0


def test_low_above_high_fails(tmp_path: Path) -> None:
    frame = _frame()
    frame.loc[5, "low"] = frame.loc[5, "high"] + 10.0
    frame.to_parquet(tmp_path / "TEST__1d.parquet")
    assert _run(tmp_path) == 1


def test_close_outside_range_fails(tmp_path: Path) -> None:
    frame = _frame()
    frame.loc[7, "close"] = frame.loc[7, "high"] + 5.0
    frame.to_parquet(tmp_path / "TEST__1d.parquet")
    assert _run(tmp_path) == 1


def test_unsorted_timestamps_fail(tmp_path: Path) -> None:
    frame = _frame()
    shuffled = pd.concat([frame.iloc[:40], frame.iloc[40:].iloc[::-1]])
    shuffled.to_parquet(tmp_path / "TEST__1d.parquet")
    assert _run(tmp_path) == 1


def test_duplicate_timestamps_fail(tmp_path: Path) -> None:
    frame = _frame()
    duplicated = pd.concat([frame, frame.tail(1)], ignore_index=True)
    duplicated.to_parquet(tmp_path / "TEST__1d.parquet")
    assert _run(tmp_path) == 1


def test_all_zero_volume_fails(tmp_path: Path) -> None:
    """A file with no volume can never finish volume-quality warmup."""
    _frame(volume=False).to_parquet(tmp_path / "TEST__1d.parquet")
    assert _run(tmp_path) == 1


def test_negative_volume_fails(tmp_path: Path) -> None:
    frame = _frame()
    frame.loc[3, "volume"] = -1.0
    frame.to_parquet(tmp_path / "TEST__1d.parquet")
    assert _run(tmp_path) == 1


def test_missing_canonical_column_fails(tmp_path: Path) -> None:
    _frame().drop(columns=["source"]).to_parquet(tmp_path / "TEST__1d.parquet")
    assert _run(tmp_path) == 1


def test_mixed_timeframes_in_one_file_fails(tmp_path: Path) -> None:
    frame = _frame()
    frame.loc[10, "timeframe"] = "4h"
    frame.to_parquet(tmp_path / "TEST__1d.parquet")
    assert _run(tmp_path) == 1


def test_short_file_warns_but_passes(tmp_path: Path) -> None:
    _frame(bars=20).to_parquet(tmp_path / "TEST__1d.parquet")
    assert _run(tmp_path) == 0
    assert verify_ohlcv.main(["--archive", str(tmp_path), "--strict"]) == 1


def test_size_budget_fails(tmp_path: Path) -> None:
    _frame(bars=500).to_parquet(tmp_path / "TEST__1d.parquet")
    assert verify_ohlcv.main(["--archive", str(tmp_path), "--budget-mb", "0.0001"]) == 1


def test_size_only_skips_content_checks(tmp_path: Path) -> None:
    frame = _frame()
    frame.loc[5, "low"] = frame.loc[5, "high"] + 10.0
    frame.to_parquet(tmp_path / "TEST__1d.parquet")
    assert _run(tmp_path) == 1
    assert verify_ohlcv.main(["--archive", str(tmp_path), "--size-only"]) == 0


def test_wider_daily_span_passes(tmp_path: Path) -> None:
    """Longer daily history than intraday history is normal, not a defect.

    Measured on the real archive: daily bars start 2024-10 while hourly bars only
    start 2025-06. Treating that as corruption would block the entire archive for
    a property every provider has.
    """
    daily = _frame(bars=120)
    hourly = _frame(bars=120, seed=2)
    hourly["timeframe"] = "1h"
    hourly["timestamp"] = pd.date_range(
        "2024-03-01", periods=120, freq="1h", tz="Europe/Istanbul",
    )
    daily.to_parquet(tmp_path / "TEST__1d.parquet")
    hourly.to_parquet(tmp_path / "TEST__1h.parquet")
    assert _run(tmp_path) == 0


def test_intraday_span_outside_daily_fails(tmp_path: Path) -> None:
    """The real defect: intraday data reaching past the daily series."""
    daily = _frame(bars=120)
    hourly = _frame(bars=120, seed=2)
    hourly["timeframe"] = "1h"
    hourly["timestamp"] = pd.date_range(
        "2024-01-01", periods=120, freq="1h", tz="Europe/Istanbul",
    )
    daily = daily.iloc[60:]  # daily series starts later than hourly
    daily.to_parquet(tmp_path / "TEST__1d.parquet")
    hourly.to_parquet(tmp_path / "TEST__1h.parquet")
    assert _run(tmp_path) == 1


def test_swapped_timeframes_fail(tmp_path: Path) -> None:
    """Hourly range wider than daily range means the pair was swapped."""
    daily = _frame(bars=120)
    hourly = _frame(bars=120, seed=2)
    hourly["timeframe"] = "1h"
    hourly["timestamp"] = pd.date_range(
        "2024-01-01", periods=120, freq="1h", tz="Europe/Istanbul",
    )
    hourly["high"] = hourly["close"] + 50.0
    hourly["low"] = hourly["close"] - 50.0
    daily.to_parquet(tmp_path / "TEST__1d.parquet")
    hourly.to_parquet(tmp_path / "TEST__1h.parquet")
    assert _run(tmp_path) == 1


def test_macro_instrument_without_volume_warns_only(tmp_path: Path) -> None:
    """An index genuinely has no volume; inventing some would be corruption."""
    import json

    _frame(volume=False).to_parquet(tmp_path / "XU100__1d.parquet")
    (tmp_path / "_instruments.json").write_text(
        json.dumps({"XU100": "macro"}), encoding="utf-8",
    )
    assert _run(tmp_path) == 0
    assert verify_ohlcv.main(["--archive", str(tmp_path), "--strict"]) == 1


def test_equity_without_volume_fails_even_with_manifest(tmp_path: Path) -> None:
    import json

    _frame(volume=False).to_parquet(tmp_path / "THYAO__1d.parquet")
    (tmp_path / "_instruments.json").write_text(
        json.dumps({"THYAO": "equity"}), encoding="utf-8",
    )
    assert _run(tmp_path) == 1


def test_unreadable_parquet_fails(tmp_path: Path) -> None:
    (tmp_path / "TEST__1d.parquet").write_bytes(b"not a parquet file")
    assert _run(tmp_path) == 1


@pytest.mark.parametrize("bars", [30, 59, 60, 61])
def test_warmup_warning_boundary(tmp_path: Path, bars: int) -> None:
    _frame(bars=bars).to_parquet(tmp_path / "TEST__1d.parquet")
    strict_fails = verify_ohlcv.main(["--archive", str(tmp_path), "--strict"]) == 1
    assert strict_fails is (bars < verify_ohlcv.MIN_USEFUL_BARS)
