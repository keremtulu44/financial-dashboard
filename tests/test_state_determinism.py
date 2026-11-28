"""Guards for the state/determinism policy in docs/state_determinism_policy.md.

These are the invariants that make replay reproducible. Each one corresponds to
a claim the policy document makes about the system.
"""

from __future__ import annotations

import ast
import os
import pathlib
import shutil


SRC = pathlib.Path(__file__).parents[1] / "src" / "financial_dashboard"


def _dotted(node: ast.AST) -> str:
    """Render ``a.b.c`` for an Attribute/Name chain, else ""."""

    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return ""


def test_analytics_layer_imports_without_touching_the_filesystem(tmp_path) -> None:
    """Importing an engine must not create files or depend on the cwd.

    This is checked behaviourally, in a fresh interpreter: a syntax rule would
    flag harmless constructors like ``time(10, 0)`` while missing anything
    effectful that does not look suspicious.
    """

    import subprocess
    import sys

    script = (
        "import importlib, pkgutil, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import financial_dashboard as fd\n"
        "mods = [m.name for m in pkgutil.walk_packages(fd.__path__, fd.__name__ + '.')]\n"
        "mods = [m for m in mods if '.ui' not in m]\n"
        "for name in mods:\n"
        "    importlib.import_module(name)\n"
        "print(len(mods))\n"
    )
    before = set(tmp_path.iterdir())
    result = subprocess.run(
        [sys.executable, "-c", script, str(SRC.parent)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    created = set(tmp_path.iterdir()) - before
    assert created == set(), f"importing the analytics layer created: {created}"


def test_analytics_layer_contains_no_wallclock_or_rng() -> None:
    """Replay must not read the clock or a random source.

    Only attribute calls count: ``time(10, 0)`` builds a ``datetime.time`` and is
    a constant, while ``time.time()`` or ``datetime.now()`` are reads of the
    outside world.
    """

    clock_attrs = {"now", "utcnow", "today", "monotonic", "perf_counter", "time"}
    rng_roots = {"random", "np.random", "numpy.random", "secrets"}
    offenders = []

    for module in sorted(SRC.rglob("*.py")):
        if "/ui/" in module.as_posix():
            continue
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            dotted = _dotted(call.func)
            if not dotted:
                continue
            if dotted in ("time.time", "datetime.datetime.now", "datetime.datetime.utcnow",
                          "datetime.date.today", "datetime.datetime.today",
                          "time.monotonic", "time.perf_counter"):
                offenders.append(f"{module.relative_to(SRC)}:{call.lineno} -> {dotted}()")
                continue
            root = dotted.rsplit(".", 1)[0] if "." in dotted else ""
            if root in rng_roots or dotted.startswith(("random.", "np.random.", "numpy.random.", "secrets.")):
                offenders.append(f"{module.relative_to(SRC)}:{call.lineno} -> {dotted}()")
            elif "." in dotted and dotted.rsplit(".", 1)[1] in clock_attrs and root in ("time", "datetime", "pd", "pandas", "datetime.datetime"):
                offenders.append(f"{module.relative_to(SRC)}:{call.lineno} -> {dotted}()")

    assert offenders == [], "nondeterministic calls:\n" + "\n".join(offenders)


def test_only_the_parquet_store_writes_to_disk() -> None:
    """The cache is the single durable artifact and it has one writer."""

    writers = []
    for module in sorted(SRC.rglob("*.py")):
        source = module.read_text(encoding="utf-8")
        for token in ("to_parquet", "write_parquet", "sqlite3.connect", "pickle.dump"):
            if token in source:
                writers.append(f"{module.relative_to(SRC)} -> {token}")
    assert writers == ["data/parquet_store.py -> to_parquet"], (
        "unexpected durable writers: " + repr(writers)
    )


def test_replay_is_a_pure_function_of_cache_content(tmp_path) -> None:
    """Same bytes in, same facts out — regardless of file timestamps."""

    from financial_dashboard.ui.runtime import replay_cached_workspace
    from financial_dashboard.engines.three_domain_observer import (
        FOUNDATION_OBSERVER_TIMEFRAMES,
    )
    from _ui_test_data import make_ui_store

    first = tmp_path / "first"
    make_ui_store(first)

    def digest(root):
        workspace = replay_cached_workspace(
            str(root),
            symbol="THYAO",
            timeframes=FOUNDATION_OBSERVER_TIMEFRAMES,
            pattern_profile="Dengeli",
        )
        return repr([
            getattr(getattr(workspace, name), "result", None)
            for name in (
                "observer", "ham", "volume", "stabil_support", "volatility",
                "liquidity", "order_block", "fvg_engulfing", "targeting",
                "semantic_targeting",
            )
        ])

    baseline = digest(first)
    assert digest(first) == baseline

    second = tmp_path / "second"
    shutil.copytree(first, second)
    for path in second.glob("*.parquet"):
        stat = path.stat()
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 987_654_321))
    assert digest(second) == baseline
