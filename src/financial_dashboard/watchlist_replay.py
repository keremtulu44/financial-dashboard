"""Watchlist batch replay: descriptive cross-symbol workspace summaries.

The watchlist layer runs the existing ``MarketAnalysisWorkspace`` replay for
every requested cached symbol and condenses each replay into one descriptive
summary row. It introduces no new analytical authority:

- every field is read from an existing workspace output (observer snapshots,
  domain results, targeting clusters, Stabil Support lifecycle);
- symbols that cannot be replayed fail visibly as a descriptive error row;
- the archive is an append-only JSONL log, one line per symbol per run;
- nothing in this module produces actions, recommendations or predictions.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from financial_dashboard.analysis_config import ANALYSIS_TIMEFRAMES, normalize_timeframes
from financial_dashboard.data.identity import normalize_symbol
from financial_dashboard.data.parquet_store import ParquetOHLCVStore
from financial_dashboard.market_workspace import (
    MarketAnalysisWorkspace,
    WorkspaceDomainStatus,
    replay_market_workspace_from_cache,
)

DEFAULT_CACHE_ROOT = os.environ.get("FINANCIAL_DASHBOARD_CACHE", "./data/cache")
DEFAULT_ARCHIVE_PATH = "storage/watchlist/archive.jsonl"

ARCHIVE_SCHEMA_VERSION = 1

_CACHE_FILE_PATTERN = re.compile(r"^(?P<symbol>.+)__(?P<timeframe>.+)\.parquet$")

# Observer foundation is required by the workspace runner: a completed replay
# implies it is READY, so it has no dedicated WorkspaceDomainResult field.
_DOMAIN_LABELS = (
    ("ham_evidence", "ham"),
    ("volume_participation", "volume"),
    ("stabil_support", "stabil_support"),
    ("volatility", "volatility"),
    ("liquidity", "liquidity"),
    ("order_block", "order_block"),
    ("fvg_engulfing", "fvg_engulfing"),
    ("targeting", "targeting"),
    ("semantic_targeting", "semantic_targeting"),
)


class WatchlistReplayStatus(StrEnum):
    READY = "READY"
    ERROR = "ERROR"


@dataclass(frozen=True, slots=True)
class WatchlistCacheStatus:
    """Raw cache presence for one symbol/timeframe, before any engine runs."""

    timeframe: str
    row_count: int
    closed_complete_row_count: int
    latest_timestamp: str | None


@dataclass(frozen=True, slots=True)
class WatchlistTargetSummary:
    side: str
    kind: str
    quality: str
    distance_percent: float
    distance_atr: float
    liquidity_anchor: float | None
    independent_origin_count: int
    raw_source_count: int
    timeframes: tuple[str, ...]
    roles: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WatchlistSymbolSummary:
    """One descriptive row per symbol. Every field mirrors a workspace output."""

    symbol: str
    replay_status: WatchlistReplayStatus
    replay_error: str | None = None
    missing_timeframes: tuple[str, ...] = ()
    cache_statuses: tuple[WatchlistCacheStatus, ...] = ()
    fingerprint: tuple[tuple[str, int, int], ...] | None = None
    as_of: str | None = None
    observer_state: str | None = None
    mtf_pressure: str | None = None
    recovery_evidence: str | None = None
    location_state: str | None = None
    up_structure_stage: str | None = None
    down_structure_stage: str | None = None
    observer_tensions: tuple[str, ...] = ()
    domain_statuses: dict[str, str] = field(default_factory=dict)
    domain_errors: dict[str, str] = field(default_factory=dict)
    reference_price: float | None = None
    reference_timeframe: str | None = None
    cluster_count: int | None = None
    liquidity_target_count: int | None = None
    technical_zone_count: int | None = None
    nearest_upside: WatchlistTargetSummary | None = None
    nearest_downside: WatchlistTargetSummary | None = None
    stabil_validity: str | None = None
    stabil_dynamics: str | None = None
    stabil_distance_percent: float | None = None

    @property
    def is_ready(self) -> bool:
        return self.replay_status is WatchlistReplayStatus.READY


def discover_watchlist_symbols(cache_root: str | Path) -> list[str]:
    """Return the sorted set of symbols present as ``SYMBOL__timeframe.parquet``."""

    root = Path(cache_root)
    symbols: set[str] = set()
    if root.exists():
        for path in root.iterdir():
            match = _CACHE_FILE_PATTERN.match(path.name)
            if match is not None:
                symbols.add(match.group("symbol"))
    return sorted(symbols)


def load_watchlist_file(path: str | Path) -> list[str]:
    """Read one symbol per line; blank lines and ``#`` comments are ignored."""

    symbols: list[str] = []
    seen: set[str] = set()
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        symbol = line.upper()
        if symbol not in seen:
            seen.add(symbol)
            symbols.append(symbol)
    return symbols


def _cache_statuses(store: ParquetOHLCVStore, symbol: str, timeframes: tuple[str, ...]) -> tuple[WatchlistCacheStatus, ...]:
    rows: list[WatchlistCacheStatus] = []
    for timeframe in timeframes:
        frame = store.load(symbol, timeframe)
        if frame.empty:
            rows.append(WatchlistCacheStatus(timeframe=timeframe, row_count=0, closed_complete_row_count=0, latest_timestamp=None))
            continue
        if "is_closed" in frame.columns and "is_complete" in frame.columns:
            closed_complete = int((frame["is_closed"].fillna(False).astype(bool) & frame["is_complete"].fillna(False).astype(bool)).sum())
        else:
            closed_complete = int(len(frame))
        latest = frame.iloc[-1]["timestamp"]
        rows.append(WatchlistCacheStatus(
            timeframe=timeframe,
            row_count=int(len(frame)),
            closed_complete_row_count=closed_complete,
            latest_timestamp=pd_timestamp_to_iso(latest),
        ))
    return tuple(rows)


def _missing_timeframes(statuses: tuple[WatchlistCacheStatus, ...]) -> tuple[str, ...]:
    return tuple(status.timeframe for status in statuses if status.closed_complete_row_count == 0)


def _target_summary(cluster: Any) -> WatchlistTargetSummary:
    return WatchlistTargetSummary(
        side=str(cluster.side.value) if hasattr(cluster.side, "value") else str(cluster.side),
        kind=str(cluster.kind.value) if hasattr(cluster.kind, "value") else str(cluster.kind),
        quality=str(cluster.quality.value) if hasattr(cluster.quality, "value") else str(cluster.quality),
        distance_percent=float(cluster.distance_percent),
        distance_atr=float(cluster.distance_atr),
        liquidity_anchor=None if cluster.liquidity_anchor is None else float(cluster.liquidity_anchor),
        independent_origin_count=int(cluster.independent_origin_count),
        raw_source_count=int(cluster.raw_source_count),
        timeframes=tuple(cluster.timeframes_present),
        roles=tuple(role.value if hasattr(role, "value") else str(role) for role in cluster.roles_present),
    )


def _collect_observer(workspace: MarketAnalysisWorkspace) -> dict[str, Any]:
    observer = workspace.observer
    observation = observer.observation
    return {
        "as_of": pd_timestamp_to_iso(observation.as_of),
        "observer_state": observation.state.value,
        "mtf_pressure": observer.pressure.state.value,
        "recovery_evidence": observer.pressure.recovery_status.value,
        "location_state": observer.location.state.value,
        "up_structure_stage": observer.structure.upward.stage.value,
        "down_structure_stage": observer.structure.downward.stage.value,
        "observer_tensions": tuple(tension.value for tension in observation.tensions),
    }


def _collect_domains(workspace: MarketAnalysisWorkspace) -> tuple[dict[str, str], dict[str, str]]:
    statuses: dict[str, str] = {"observer_foundation": "READY"}
    errors: dict[str, str] = {}
    for label, attribute in _DOMAIN_LABELS:
        domain = getattr(workspace, attribute)
        statuses[label] = domain.status.value
        if domain.status is WorkspaceDomainStatus.ERROR and domain.error_type is not None:
            errors[label] = f"{domain.error_type}: {domain.error_message}"
    return statuses, errors


def _collect_targeting(workspace: MarketAnalysisWorkspace) -> dict[str, Any]:
    targeting = workspace.targeting
    if targeting.status is WorkspaceDomainStatus.ERROR:
        return {}
    snapshot = targeting.result
    liquidity_count = sum(1 for cluster in snapshot.clusters if cluster.kind.value == "LIQUIDITY_TARGET")
    return {
        "reference_price": float(snapshot.current_price),
        "reference_timeframe": snapshot.reference_timeframe,
        "cluster_count": len(snapshot.clusters),
        "liquidity_target_count": liquidity_count,
        "technical_zone_count": len(snapshot.clusters) - liquidity_count,
        "nearest_upside": None if snapshot.nearest_upside_target is None else _target_summary(snapshot.nearest_upside_target),
        "nearest_downside": None if snapshot.nearest_downside_target is None else _target_summary(snapshot.nearest_downside_target),
    }


def _collect_stabil_support(workspace: MarketAnalysisWorkspace) -> dict[str, Any]:
    stabil = workspace.stabil_support
    if stabil.status is WorkspaceDomainStatus.ERROR:
        return {}
    snapshot = stabil.result.snapshot
    return {
        "stabil_validity": snapshot.validity.value,
        "stabil_dynamics": snapshot.dynamics.value,
        "stabil_distance_percent": None if snapshot.distance_pct is None else float(snapshot.distance_pct),
    }


def build_watchlist_summary(
    cache_root: str | Path,
    symbol: str,
    *,
    timeframes: tuple[str, ...] = ANALYSIS_TIMEFRAMES,
    pattern_profile: str | None = None,
) -> WatchlistSymbolSummary:
    """Replay one symbol and condense the workspace into a descriptive row."""

    normalized_symbol = normalize_symbol(symbol)
    normalized_timeframes = normalize_timeframes(timeframes, supported=ANALYSIS_TIMEFRAMES, label="watchlist")
    store = ParquetOHLCVStore(cache_root)
    cache_statuses = _cache_statuses(store, normalized_symbol, normalized_timeframes)

    try:
        workspace = replay_market_workspace_from_cache(
            cache_root,
            symbol=normalized_symbol,
            timeframes=normalized_timeframes,
            pattern_profile=pattern_profile,
        )
    except Exception as error:  # descriptive failure per symbol, never silent
        return WatchlistSymbolSummary(
            symbol=normalized_symbol,
            replay_status=WatchlistReplayStatus.ERROR,
            replay_error=f"{type(error).__name__}: {error}",
            missing_timeframes=_missing_timeframes(cache_statuses),
            cache_statuses=cache_statuses,
        )

    observer_fields = _collect_observer(workspace)
    domain_statuses, domain_errors = _collect_domains(workspace)
    targeting_fields = _collect_targeting(workspace)
    stabil_fields = _collect_stabil_support(workspace)

    return WatchlistSymbolSummary(
        symbol=normalized_symbol,
        replay_status=WatchlistReplayStatus.READY,
        missing_timeframes=_missing_timeframes(cache_statuses),
        cache_statuses=cache_statuses,
        fingerprint=workspace.fingerprint,
        domain_statuses=domain_statuses,
        domain_errors=domain_errors,
        **observer_fields,
        **targeting_fields,
        **stabil_fields,
    )


def build_watchlist_summaries(
    cache_root: str | Path,
    symbols: list[str],
    *,
    timeframes: tuple[str, ...] = ANALYSIS_TIMEFRAMES,
    pattern_profile: str | None = None,
) -> list[WatchlistSymbolSummary]:
    """Replay every requested symbol; one symbol's failure never stops the batch."""

    ordered: list[str] = []
    seen: set[str] = set()
    for raw_symbol in symbols:
        symbol = raw_symbol.strip().upper()
        if symbol and symbol not in seen:
            seen.add(symbol)
            ordered.append(symbol)
    return [
        build_watchlist_summary(
            cache_root,
            symbol,
            timeframes=timeframes,
            pattern_profile=pattern_profile,
        )
        for symbol in ordered
    ]


def summary_table_rows(summaries: list[WatchlistSymbolSummary]) -> list[dict[str, object]]:
    """Compact console/UI rows: one dict per symbol summary."""

    rows: list[dict[str, object]] = []
    for summary in summaries:
        rows.append({
            "Symbol": summary.symbol,
            "Replay": summary.replay_status.value,
            "Observer state": summary.observer_state or "—",
            "MTF pressure": summary.mtf_pressure or "—",
            "Location": summary.location_state or "—",
            "Reference price": summary.reference_price,
            "Upside %": None if summary.nearest_upside is None else round(summary.nearest_upside.distance_percent, 2),
            "Downside %": None if summary.nearest_downside is None else round(summary.nearest_downside.distance_percent, 2),
            "Clusters": summary.cluster_count,
            "Missing TF": ",".join(summary.missing_timeframes) or "—",
            "Error": summary.replay_error or "—",
        })
    return rows


def pd_timestamp_to_iso(value: Any) -> str | None:
    """Serialize pandas/ISO timestamps deterministically; NaT/NaN become None."""

    if value is None:
        return None
    try:
        if value != value:  # NaN-like (NaN != NaN)
            return None
    except TypeError:
        pass
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _json_safe(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return None
        return value
    if isinstance(value, bool | int | str):
        return value
    if hasattr(value, "isoformat"):
        try:
            if value != value:
                return None
        except TypeError:
            pass
        return value.isoformat()
    return str(value)


def summary_payload(summary: WatchlistSymbolSummary) -> dict[str, Any]:
    """Full JSON-ready projection of one symbol summary."""

    return {
        "symbol": summary.symbol,
        "replay_status": summary.replay_status.value,
        "replay_error": summary.replay_error,
        "missing_timeframes": list(summary.missing_timeframes),
        "fingerprint": summary.fingerprint,
        "cache": [
            {
                "timeframe": status.timeframe,
                "row_count": status.row_count,
                "closed_complete_row_count": status.closed_complete_row_count,
                "latest_timestamp": status.latest_timestamp,
            }
            for status in summary.cache_statuses
        ],
        "observer": {
            "as_of": summary.as_of,
            "state": summary.observer_state,
            "mtf_pressure": summary.mtf_pressure,
            "recovery_evidence": summary.recovery_evidence,
            "location_state": summary.location_state,
            "up_structure_stage": summary.up_structure_stage,
            "down_structure_stage": summary.down_structure_stage,
            "tensions": list(summary.observer_tensions),
        },
        "domains": {
            "statuses": dict(summary.domain_statuses),
            "errors": dict(summary.domain_errors),
        },
        "reference_price": summary.reference_price,
        "reference_timeframe": summary.reference_timeframe,
        "targeting": {
            "cluster_count": summary.cluster_count,
            "liquidity_target_count": summary.liquidity_target_count,
            "technical_zone_count": summary.technical_zone_count,
            "nearest_upside": _target_payload(summary.nearest_upside),
            "nearest_downside": _target_payload(summary.nearest_downside),
        },
        "stabil_support": {
            "validity": summary.stabil_validity,
            "dynamics": summary.stabil_dynamics,
            "distance_percent": summary.stabil_distance_percent,
        },
    }


def _target_payload(target: WatchlistTargetSummary | None) -> dict[str, Any] | None:
    if target is None:
        return None
    return {
        "side": target.side,
        "kind": target.kind,
        "quality": target.quality,
        "distance_percent": target.distance_percent,
        "distance_atr": target.distance_atr,
        "liquidity_anchor": target.liquidity_anchor,
        "independent_origin_count": target.independent_origin_count,
        "raw_source_count": target.raw_source_count,
        "timeframes": list(target.timeframes),
        "roles": list(target.roles),
    }


def archive_run(
    archive_path: str | Path,
    summaries: list[WatchlistSymbolSummary],
    *,
    cache_root: str | Path,
    timeframes: tuple[str, ...],
    started_at: str,
) -> Path:
    """Append one JSONL line per symbol summary; parent directories are created."""

    path = Path(archive_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    finished_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with path.open("a", encoding="utf-8") as handle:
        for summary in summaries:
            line = {
                "schema_version": ARCHIVE_SCHEMA_VERSION,
                "run_id": run_id,
                "started_at": started_at,
                "finished_at": finished_at,
                "cache_root": str(cache_root),
                "timeframes": list(timeframes),
                "summary": _json_safe(summary_payload(summary)),
            }
            handle.write(json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n")
    return path


__all__ = [
    "ARCHIVE_SCHEMA_VERSION",
    "DEFAULT_ARCHIVE_PATH",
    "DEFAULT_CACHE_ROOT",
    "WatchlistCacheStatus",
    "WatchlistReplayStatus",
    "WatchlistSymbolSummary",
    "WatchlistTargetSummary",
    "archive_run",
    "build_watchlist_summary",
    "build_watchlist_summaries",
    "discover_watchlist_symbols",
    "load_watchlist_file",
    "pd_timestamp_to_iso",
    "summary_payload",
    "summary_table_rows",
]
