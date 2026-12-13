"""Axis-safe shape helpers for subplot-aware chart layers.

``Figure.add_hrect`` / ``add_hline`` replicate a shape onto every matching y
axis when ``row``/``col`` are omitted, which would smear price-axis overlays
onto the volume context panel. These helpers bind the shape to the first row
(price axis) on subplot figures and fall back to explicit ``yref`` on plain
figures built without ``make_subplots``.
"""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

_ROW_ERROR_SENTENCES = ("row", "col")


def add_hrect_on_price_axis(figure: go.Figure, **kwargs: Any) -> None:
    try:
        figure.add_hrect(row=1, col=1, **kwargs)
    except ValueError:
        figure.add_hrect(yref="y", **kwargs)


def add_hline_on_price_axis(figure: go.Figure, **kwargs: Any) -> None:
    try:
        figure.add_hline(row=1, col=1, **kwargs)
    except ValueError:
        figure.add_hline(yref="y", **kwargs)


__all__ = [
    "add_hline_on_price_axis",
    "add_hrect_on_price_axis",
]
