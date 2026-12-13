from __future__ import annotations

from typing import Iterable

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from financial_dashboard.targeting.models import TargetingSnapshot
from financial_dashboard.three_domain_replay import ThreeDomainReplayResult
from financial_dashboard.ui.chart_layers import (
    add_location_layers,
    add_structure_events,
    add_targeting_layers,
)


def make_market_figure(
    result: ThreeDomainReplayResult,
    *,
    timeframe: str,
    zone_timeframes: Iterable[str] = (),
    bar_limit: int = 300,
    show_events: bool = True,
    show_confluence: bool = False,
    show_conflicts: bool = False,
    targeting: TargetingSnapshot | None = None,
    show_nearest_targets: bool = False,
    show_all_target_clusters: bool = False,
) -> go.Figure:
    """Compose a read-only market chart from independent domain overlays.

    Row 1 is the closed+complete candlestick with domain overlays bound to the
    price axis (``yref="y"``); row 2 is a volume context panel.
    """

    replay = result.structure_location.replay_for(timeframe)
    frame = replay.input_batch.frame.tail(max(20, int(bar_limit))).copy()
    figure = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        row_heights=(0.78, 0.22),
        vertical_spacing=0.03,
    )
    figure.add_trace(
        go.Candlestick(
            x=frame["timestamp"],
            open=frame["open"],
            high=frame["high"],
            low=frame["low"],
            close=frame["close"],
            name=f"{result.symbol} {timeframe}",
            increasing_line_color="#2ea043",
            decreasing_line_color="#da3633",
        ),
        row=1,
        col=1,
    )
    if frame.empty:
        figure.update_layout(
            title={
                "text": f"{result.symbol} · {timeframe} · closed + complete replay",
                "x": 0.01,
            },
            height=620,
            margin={"l": 20, "r": 20, "t": 55, "b": 20},
            hovermode="x unified",
            legend={"orientation": "h"},
            xaxis_rangeslider_visible=False,
            template="plotly_white",
        )
        return figure

    volume_colors = [
        "#2ea043" if close >= open_ else "#da3633"
        for close, open_ in zip(frame["close"], frame["open"])
    ]
    figure.add_trace(
        go.Bar(
            x=frame["timestamp"],
            y=frame["volume"],
            name="Hacim",
            marker={"color": volume_colors, "opacity": 0.55},
            showlegend=False,
        ),
        row=2,
        col=1,
    )

    first_timestamp = pd.Timestamp(frame.iloc[0]["timestamp"])
    last_timestamp = pd.Timestamp(frame.iloc[-1]["timestamp"])
    selected_zone_timeframes = tuple(zone_timeframes) or (timeframe,)

    add_location_layers(
        figure,
        result,
        first_timestamp=first_timestamp,
        last_timestamp=last_timestamp,
        zone_timeframes=selected_zone_timeframes,
        show_confluence=show_confluence,
        show_conflicts=show_conflicts,
    )
    if show_events:
        add_structure_events(figure, result, timeframe=timeframe)
    if targeting is not None and (show_nearest_targets or show_all_target_clusters):
        add_targeting_layers(
            figure,
            targeting,
            show_nearest=show_nearest_targets,
            show_all_clusters=show_all_target_clusters,
        )

    figure.update_layout(
        title={
            "text": f"{result.symbol} · {timeframe} · closed + complete replay",
            "x": 0.01,
        },
        height=780,
        margin={"l": 20, "r": 20, "t": 55, "b": 20},
        hovermode="x unified",
        legend={"orientation": "h"},
        xaxis_rangeslider_visible=False,
        template="plotly_white",
        bargap=0,
    )
    figure.update_xaxes(title_text="Timestamp", row=2, col=1)
    figure.update_yaxes(title_text="Price", row=1, col=1, fixedrange=False)
    figure.update_yaxes(title_text="Volume", row=2, col=1, fixedrange=True)
    return figure
