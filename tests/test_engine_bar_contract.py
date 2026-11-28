from __future__ import annotations

import pandas as pd
import pytest

from financial_dashboard.engines.base import REQUIRED_BAR_FIELDS, normalize_bar
from financial_dashboard.engines.order_block_engine import OrderBlockEngine
from financial_dashboard.engines.volatility_bands_fib_engine import VolatilityBandsFibEngine
from financial_dashboard.engines.volatility_direction_transition import VolatilityDirectionTransitionEngine


def _bar(**overrides) -> dict:
    row = {
        "timestamp": pd.Timestamp("2026-01-02 10:00", tz="Europe/Istanbul"),
        "open": 100.0,
        "high": 103.0,
        "low": 99.0,
        "close": 102.0,
        "volume": 1000.0,
    }
    row.update(overrides)
    return row


def test_timestamp_is_a_required_bar_field() -> None:
    assert "timestamp" in REQUIRED_BAR_FIELDS
    with pytest.raises(ValueError, match="missing required field: timestamp"):
        normalize_bar({k: v for k, v in _bar().items() if k != "timestamp"})


def test_normalize_bar_defaults_close_flags_but_never_invents_a_timestamp() -> None:
    normalized = normalize_bar(_bar())
    assert normalized["is_closed"] is True
    assert normalized["is_complete"] is True
    assert normalized["timestamp"] == _bar()["timestamp"]


@pytest.mark.parametrize(
    "engine_factory",
    [
        OrderBlockEngine,
        VolatilityBandsFibEngine,
        lambda: VolatilityDirectionTransitionEngine(),
    ],
    ids=["order_block", "volatility_bands_fib", "volatility_direction_transition"],
)
def test_engines_reject_a_bar_without_timestamp(engine_factory) -> None:
    """A bar without a timestamp has no causal availability.

    It used to pass the order-block contract, reach target evidence with
    source_time=None, and fall back to an availability of None — a fact that
    claimed to be knowable at no particular time.
    """

    engine = engine_factory()
    without_timestamp = {k: v for k, v in _bar().items() if k != "timestamp"}

    with pytest.raises(ValueError, match="missing required field: timestamp"):
        engine.update(without_timestamp)

    # The rejected bar must not advance state: some engines expose an empty
    # initial snapshot in __init__, so assert on the timestamp, not on None.
    snapshot = engine.snapshot()
    assert snapshot is None or getattr(snapshot, "timestamp", None) is None
