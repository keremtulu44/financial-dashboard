"""Visual presentation helpers for the Streamlit inspection UI.

Everything here is presentation-only: state strings are mapped to colors and
small HTML fragments. No value is derived, judged or decorated into anything
beyond its descriptive meaning. Colors follow a fixed vocabulary:

- green: bullish/active/ready/fresh states;
- red: bearish/error/stale/breach states;
- amber: transitional/limited/insufficient states;
- gray: neutral or unknown states.
"""

from __future__ import annotations

import html
from typing import Sequence

CSS = """
.fd-chip{display:inline-block;padding:.14rem .62rem;border-radius:999px;font-size:.78rem;
  font-weight:600;letter-spacing:.02em;margin:0 .3rem .3rem 0;white-space:nowrap;}
.fd-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:.6rem;}
.fd-card{border:1px solid rgba(128,128,128,.25);border-radius:.8rem;padding:.7rem .85rem;
  background:rgba(128,128,128,.045);height:100%;}
.fd-card h4{margin:0 0 .35rem 0;font-size:1rem;display:flex;align-items:center;
  justify-content:space-between;gap:.4rem;}
.fd-card .fd-sub{font-size:.76rem;color:#6e7781;}
.fd-card .fd-row{margin-top:.42rem;font-size:.85rem;display:flex;flex-wrap:wrap;
  align-items:center;gap:0 .35rem;}
.fd-card .fd-num{font-variant-numeric:tabular-nums;font-weight:600;}
.fd-spark svg{display:block;}
.fd-hero{border:1px solid rgba(9,105,218,.35);
  background:linear-gradient(90deg, rgba(9,105,218,.09), rgba(9,105,218,.02));
  border-radius:.9rem;padding:.75rem 1rem;margin:.2rem 0 .7rem 0;}
.fd-error-card{border:1px solid rgba(201,60,55,.45);background:rgba(201,60,55,.06);}
"""


def inject_css() -> None:
    import streamlit as st

    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)


def esc(value: object) -> str:
    return html.escape(str(value))


_POSITIVE_KEYWORDS = (
    "BULL", "READY", "FRESH", "ACTIVE", "EXPANDING", "HOLD", "RECLAIM",
    "ESTABLISHED", "RECOVERY", "RECOVER", "SUPPORT", "OK",
)
_NEGATIVE_KEYWORDS = (
    "BEAR", "ERROR", "FAIL", "STALE", "BREACH", "BELOW", "MISSING", "INVALID",
    "UNAVAILABLE", "LOSS", "CRITICAL",
)
_ATTENTION_KEYWORDS = (
    "WARN", "LIMITED", "TRANSITION", "CONTRACTING", "PENDING", "PARTIAL",
    "WARMUP", "SKIPPED", "INSUFFICIENT", "UNKNOWN", "EMPTY", "DORMANT", "NONE",
)


def state_tone(value: object) -> tuple[str, str]:
    """Map a descriptive state string to (foreground, background) colors."""

    text = str(value).upper()
    for keyword in _NEGATIVE_KEYWORDS:
        if keyword in text:
            return "#c93c37", "#fdeceb"
    for keyword in _POSITIVE_KEYWORDS:
        if keyword in text:
            return "#1a7f37", "#e6f4ea"
    for keyword in _ATTENTION_KEYWORDS:
        if keyword in text:
            return "#9a6700", "#fff3d1"
    return "#57606a", "#eef1f4"


def chip(value: object) -> str:
    """One colored state pill; the value text is the whole label."""

    foreground, background = state_tone(value)
    return (
        f'<span class="fd-chip" style="color:{foreground};background:{background};'
        f'border:1px solid {foreground}55">{esc(value)}</span>'
    )


def chip_fixed(text: str, foreground: str, background: str) -> str:
    """One pill with explicitly chosen colors (for symmetric facts like distances)."""

    return (
        f'<span class="fd-chip" style="color:{foreground};background:{background};'
        f'border:1px solid {foreground}55">{esc(text)}</span>'
    )


def sparkline_svg(
    values: Sequence[float],
    *,
    width: int = 120,
    height: int = 28,
    color: str = "#0969da",
) -> str:
    """Tiny inline SVG line for close series; no JS, no plotly overhead."""

    clean = [float(value) for value in values if value == value]
    if len(clean) < 2:
        return ""
    low, high = min(clean), max(clean)
    span = (high - low) or 1.0
    step = width / (len(clean) - 1)
    points = " ".join(
        f"{index * step:.1f},{(height - 3) - ((value - low) / span) * (height - 6):.1f}"
        for index, value in enumerate(clean)
    )
    last_x = (len(clean) - 1) * step
    last_y = (height - 3) - ((clean[-1] - low) / span) * (height - 6)
    return (
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="sparkline">'
        f'<polyline points="{points}" fill="none" stroke="{color}" '
        f'stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>'
        f'<circle cx="{last_x:.1f}" cy="{last_y:.1f}" r="2.2" fill="{color}"/></svg>'
    )


def sparkline_color(values: Sequence[float]) -> str:
    clean = [float(value) for value in values if value == value]
    if len(clean) < 2:
        return "#0969da"
    return "#1a7f37" if clean[-1] >= clean[0] else "#c93c37"


def symbol_card(summary, sparkline_markup: str = "") -> str:
    """One grid card per watchlist symbol; errors render as red cards."""

    if not getattr(summary, "is_ready", False):
        message = esc(str(summary.replay_error or "bilinmeyen hata")[:160])
        return (
            f'<div class="fd-card fd-error-card">'
            f'<h4>{esc(summary.symbol)}<span class="fd-sub">REPLAY HATASI</span></h4>'
            f'<div class="fd-sub">{message}</div></div>'
        )

    price_text = "—" if summary.reference_price is None else f"{summary.reference_price:.2f}"
    upside_text = (
        "—" if summary.nearest_upside is None else f"%{summary.nearest_upside.distance_percent:.2f}"
    )
    downside_text = (
        "—"
        if summary.nearest_downside is None
        else f"%{summary.nearest_downside.distance_percent:.2f}"
    )
    clusters_text = "—" if summary.cluster_count is None else str(summary.cluster_count)
    liquidity_text = "—" if summary.liquidity_target_count is None else str(summary.liquidity_target_count)
    spark = f'<span class="fd-spark">{sparkline_markup}</span>' if sparkline_markup else ""
    upside_chip = (
        chip_fixed(f"Yukarı {upside_text}", "#1a7f37", "#e6f4ea")
        if upside_text != "—"
        else ""
    )
    downside_chip = (
        chip_fixed(f"Aşağı {downside_text}", "#c93c37", "#fdeceb")
        if downside_text != "—"
        else ""
    )
    return (
        f'<div class="fd-card">'
        f'<h4>{esc(summary.symbol)}{spark}</h4>'
        f'<div class="fd-row">{chip(summary.observer_state or "UNKNOWN")}{chip(summary.mtf_pressure or "UNKNOWN")}</div>'
        f'<div class="fd-row"><span class="fd-sub">Fiyat</span> <span class="fd-num">{price_text}</span>'
        f'<span class="fd-sub">· Küme</span> <span class="fd-num">{clusters_text}</span>'
        f'<span class="fd-sub">· LQ</span> <span class="fd-num">{liquidity_text}</span></div>'
        f'<div class="fd-row">{upside_chip}{downside_chip}</div>'
        f"</div>"
    )


__all__ = [
    "CSS",
    "chip",
    "chip_fixed",
    "esc",
    "inject_css",
    "sparkline_color",
    "sparkline_svg",
    "state_tone",
    "symbol_card",
]
