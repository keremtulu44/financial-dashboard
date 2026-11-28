from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from financial_dashboard.engines.auction_engine import AuctionVolumeProfileEngine
from financial_dashboard.engines.liquidity_engine import LiquidityEngine
from financial_dashboard.engines.market_structure_engine import MarketStructureEngine
from financial_dashboard.engines.pattern_compression_engine import PatternCompressionEngine
from financial_dashboard.engines.support_resistance_engine import SupportResistanceRangeEngine
from financial_dashboard.engines.volume_evidence import VolumeEvidenceEngine


def _frame(n: int = 80, seed: int = 2) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100 + np.cumsum(rng.normal(size=n))
    timestamps = pd.date_range("2026-01-01", periods=n, freq="1D", tz="UTC")
    return pd.DataFrame(
        {
            "timestamp": timestamps,
            "open": close,
            "high": close + 1.2,
            "low": close - 1.2,
            "close": close,
            "volume": 1000.0,
            "is_closed": True,
            "is_complete": True,
        }
    )


ENGINES = [
    ("market_structure", MarketStructureEngine),
    ("support_resistance", SupportResistanceRangeEngine),
    ("pattern_compression", PatternCompressionEngine),
    ("liquidity", LiquidityEngine),
    ("auction", AuctionVolumeProfileEngine),
    ("volume_evidence", lambda: VolumeEvidenceEngine(symbol="THYAO", timeframe="1d")),
]


@pytest.mark.parametrize("name,engine_factory", ENGINES, ids=[name for name, _ in ENGINES])
def test_replay_order_is_causal_not_frame_order(name, engine_factory) -> None:
    """Replay order must not depend on how the frame happens to be indexed.

    Half of the engines sorted by timestamp and half trusted the caller. The
    live path is ordered by ``prepare_engine_input``, so this never surfaced in
    the UI — but a shuffled frame silently produced a different "current bar"
    and therefore different facts.
    """

    frame = _frame()
    shuffled = frame.sample(frac=1.0, random_state=11)
    assert list(shuffled.index[:3]) != [0, 1, 2]

    ordered_results = engine_factory().replay(frame)
    shuffled_results = engine_factory().replay(shuffled)

    assert len(ordered_results) == len(shuffled_results)
    assert [getattr(item, "timestamp", None) for item in ordered_results] == [
        getattr(item, "timestamp", None) for item in shuffled_results
    ]
    assert ordered_results[-1].timestamp == frame["timestamp"].iloc[-1]


def test_stabil_trend_helpers_do_not_assume_a_range_index() -> None:
    """``iterrows`` yields a label, not a position.

    ``_atr`` and ``_true_ranges`` did ``frame.iloc[i - 1]`` with ``i`` coming
    from ``iterrows``, so any frame without a 0..n-1 index raised IndexError
    (or silently read the wrong prior close for a non-contiguous one). The
    callers reset the index today, which is why it never fired.
    """

    from financial_dashboard.engines.stabil_trend_engine import _atr, _true_ranges

    base = pd.DataFrame(
        {
            "timestamp": pd.date_range("2026-01-01", periods=20, freq="1D", tz="UTC"),
            "open": np.linspace(100, 110, 20),
            "high": np.linspace(101, 111, 20),
            "low": np.linspace(99, 109, 20),
            "close": np.linspace(100.5, 110.5, 20),
            "volume": 1000.0,
        }
    )
    shifted = base.copy()
    shifted.index = range(100, 120)

    assert _true_ranges(base) == _true_ranges(shifted)
    assert _atr(base) == _atr(shifted)
