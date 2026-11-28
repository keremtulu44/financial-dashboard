from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import pandas as pd

from .models import EngineResult

REQUIRED_BAR_FIELDS: tuple[str, ...] = (
    "timestamp",
    "open",
    "high",
    "low",
    "close",
    "volume",
)


def normalize_bar(bar: pd.Series | dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize one engine input bar.

    Every engine input bar carries ``timestamp``. Causal availability is the
    foundation of this codebase: a bar that may reach target evidence without a
    timestamp can produce ``available_at=None`` downstream and silently claim to
    be knowable at any time. Missing ``is_closed``/``is_complete`` default to
    True (the historical engine default); missing price fields are an error.
    """

    row = dict(bar)
    for key in REQUIRED_BAR_FIELDS:
        if key not in row:
            raise ValueError(f"missing required field: {key}")
    row.setdefault("is_closed", True)
    row.setdefault("is_complete", True)
    return row


class BaseEngine(ABC):
    """Common contract for replay and incremental/live engine implementations."""

    @abstractmethod
    def replay(self, frame: pd.DataFrame) -> list[EngineResult]:
        """Rebuild deterministic engine history from ordered canonical candles."""
        raise NotImplementedError

    @abstractmethod
    def update(self, bar: pd.Series | dict[str, Any]) -> EngineResult | None:
        """Advance engine state with one new candle."""
        raise NotImplementedError

    @abstractmethod
    def snapshot(self) -> EngineResult | None:
        """Return the current immutable public engine state."""
        raise NotImplementedError
