from __future__ import annotations

import plotly.graph_objects as go

from .axis import add_hline_on_price_axis, add_hrect_on_price_axis
from financial_dashboard.targeting.models import TargetCluster, TargetClusterKind, TargetingSnapshot

_FILL_COLORS = {
    TargetClusterKind.LIQUIDITY_TARGET: {
        "fill": "rgba(9, 105, 218, 0.10)",
        "line": "rgba(9, 105, 218, 0.55)",
    },
    TargetClusterKind.TECHNICAL_ZONE: {
        "fill": "rgba(110, 119, 129, 0.10)",
        "line": "rgba(110, 119, 129, 0.55)",
    },
}


def _annotation(cluster: TargetCluster) -> str:
    prefix = "LQ target" if cluster.kind is TargetClusterKind.LIQUIDITY_TARGET else "Technical zone"
    anchor = cluster.liquidity_anchor
    # The anchor price lives inside this text on purpose: a separate hline
    # annotation collides with the envelope annotation whenever the anchor sits
    # on the envelope edge.
    anchor_text = "" if anchor is None else f" · anchor={anchor:.4g}"
    return (
        f"{prefix} · {cluster.quality.value} · "
        f"{cluster.distance_atr:.2f} ATR · origins={cluster.independent_origin_count}"
        f"{anchor_text}"
    )


def add_targeting_layers(
    figure: go.Figure,
    snapshot: TargetingSnapshot | None,
    *,
    show_nearest: bool = True,
    show_all_clusters: bool = False,
) -> None:
    """Add descriptive target geometry without creating trading instructions.

    Nearest upside/downside Liquidity targets are the compact default surface.
    Full cluster rendering is opt-in because the evidence ledger can be dense.
    """
    if snapshot is None:
        return

    selected = []
    if show_all_clusters:
        selected.extend(snapshot.clusters)
    elif show_nearest:
        for cluster in (
            snapshot.nearest_upside_target,
            snapshot.nearest_downside_target,
        ):
            if cluster is not None:
                selected.append(cluster)

    seen: set[str] = set()
    for cluster in selected:
        if cluster.identity in seen:
            continue
        seen.add(cluster.identity)
        colors = _FILL_COLORS.get(
            cluster.kind,
            {"fill": "rgba(110, 119, 129, 0.10)", "line": "rgba(110, 119, 129, 0.55)"},
        )
        add_hrect_on_price_axis(
            figure,
            y0=cluster.envelope_low,
            y1=cluster.envelope_high,
            fillcolor=colors["fill"],
            line_width=1,
            line_color=colors["line"],
            annotation_text=_annotation(cluster),
            annotation_position="top right",
            annotation_font={"size": 10, "color": colors["line"]},
            layer="below",
        )
        if cluster.liquidity_anchor is not None:
            add_hline_on_price_axis(
                figure,
                y=cluster.liquidity_anchor,
                line_width=1,
                line_dash="dot",
                line_color=colors["line"],
            )
        if cluster.core_low is not None and cluster.core_high is not None:
            add_hrect_on_price_axis(
                figure,
                y0=cluster.core_low,
                y1=cluster.core_high,
                line_width=1,
                annotation_text="Core overlap",
                annotation_position="bottom left",
                layer="below",
            )


__all__ = ["add_targeting_layers"]
