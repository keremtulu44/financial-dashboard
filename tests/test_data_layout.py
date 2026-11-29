"""The data layout must survive a clone, and must not creep back into the package.

These tests do not read ``.gitignore`` and assert on its contents -- that would
pass while the layout is broken, because gitignore semantics are not line-local
(un-ignoring a directory does not un-ignore the files inside it, and a later
``*.parquet`` rule re-hides them). They ask git itself, via ``git check-ignore``,
which is the same answer a clone would get.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _is_ignored(relative: str) -> bool:
    result = _git("check-ignore", "-q", relative)
    return result.returncode == 0


def _has_git() -> bool:
    return shutil.which("git") is not None and (ROOT / ".git").exists()


needs_git = pytest.mark.skipif(not _has_git(), reason="needs a git checkout")


@needs_git
@pytest.mark.parametrize(
    "path",
    [
        "data/ohlcv/THYAO__1d.parquet",
        "data/ohlcv/AKBNK__4h.parquet",
        "data/ohlcv/_instruments.json",
        "data/raw/backfill/AKBNK_1d.csv.gz",
        "data/raw/macro/XU100_1d.csv.gz",
    ],
)
def test_market_data_is_committed(path: str) -> None:
    """The archive is the one asset that cannot be regenerated."""
    assert not _is_ignored(path), f"{path} must be committed, but git ignores it"


@needs_git
@pytest.mark.parametrize(
    "path",
    [
        ".cache/live-smoke/THYAO__1d.parquet",
        "exports/report.parquet",
        "storage/blob.parquet",
        "src/financial_dashboard/random.parquet",
        "data/tmp_export.parquet",
    ],
)
def test_scratch_data_is_not_committed(path: str) -> None:
    """Ad-hoc exports, caches and package-internal data must stay out."""
    assert _is_ignored(path), f"{path} must never be committed, but git tracks it"


def test_no_data_inside_the_python_package() -> None:
    """Market data must not ship as installed package contents."""
    package = ROOT / "src" / "financial_dashboard"
    offenders = [
        path
        for pattern in ("*.parquet", "*.csv", "*.csv.gz", "*.json")
        for path in package.rglob(pattern)
        if path.is_file() and path.suffix != ".py"
        and "__pycache__" not in path.parts
    ]
    assert offenders == [], f"data files inside the package: {offenders[:5]}"


def test_ohlcv_store_layout_matches_convention() -> None:
    """Every parquet in the archive follows SYMBOL__TIMEFRAME.parquet."""
    archive = ROOT / "data" / "ohlcv"
    if not archive.exists():
        pytest.skip("no archive in this checkout")
    for path in archive.glob("*.parquet"):
        stem = path.name.removesuffix(".parquet")
        symbol, sep, timeframe = stem.rpartition("__")
        assert sep and symbol and timeframe, f"bad archive filename: {path.name}"
        assert timeframe in {"1d", "1h", "2h", "4h", "15m", "30m"}, path.name


def test_archive_is_within_budget() -> None:
    """The repository must stay snapshottable; the cap is enforced, not hoped for."""
    archive = ROOT / "data" / "ohlcv"
    raw = ROOT / "data" / "raw"
    total = sum(
        path.stat().st_size
        for root in (archive, raw)
        if root.exists()
        for path in root.rglob("*")
        if path.is_file()
    )
    assert total < 110 * 1024 * 1024, f"data/ is {total / 1e6:.0f} MB, over the 110 MB budget"


def test_instrument_manifest_covers_the_archive() -> None:
    """Every archived symbol must be classified, so the verifier never guesses."""
    archive = ROOT / "data" / "ohlcv"
    manifest = archive / "_instruments.json"
    if not manifest.exists():
        pytest.skip("no archive in this checkout")

    import json

    kinds = json.loads(manifest.read_text(encoding="utf-8"))
    archived = {path.name.partition("__")[0] for path in archive.glob("*.parquet")}
    unclassified = archived - set(kinds)
    assert unclassified == set(), f"unclassified symbols: {sorted(unclassified)[:5]}"
    assert set(kinds.values()) <= {"equity", "macro"}
