# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Golden-master drift readout.

Consumed by each product's golden-master test. Both sides of every comparison
must be ALREADY-normalized artifact sets (``_normalize.normalize_artifacts``):
``{artifact_name: artifact}`` with the artifacts themselves keyed mappings —
``api_corpus`` by ``"<ACT> <METHOD> <path>"`` and ``db_end_state`` by table
name.

Each product writes its actuals to its own last-run folder,
``tests/golden/.last_run/<product>/`` (:func:`last_run_dir_for`). A shared folder
held only whichever product drifted last, so it could not show both products'
output side by side. The gate test clears its folder before every run
(:func:`clear_last_run`), so what the folder holds always came from the run
that just finished, never from an older failure.

On drift, :func:`drift_report`:

1. writes all normalized actuals to the product's last-run folder (one JSON
   file per artifact, deterministic format), and
2. returns a printable report — a per-section tally naming keys in the same
   NEW / DRIFT / REMOVED style as the response-shape snapshots, closed by
   the ``git diff --no-index`` one-liner for the full view.

No drift returns ``None`` and writes nothing, unless ``always_write`` is set.
``GOLDEN_WRITE_LAST_RUN=1`` turns that on (:func:`always_write_requested`):
every run then writes its actuals, so two runs — say of two checkouts of the
same code, before and after a large file move — can be compared directly with
``diff -r`` even when neither drifts from its master. The module never prints
— the gate test surfaces the report through its assertion message, mirroring
the response-shapes test.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pytest

GOLDEN_DIR = Path(__file__).parent
# The parent of every product's last-run folder; nothing is written here directly.
LAST_RUN_ROOT = GOLDEN_DIR / ".last_run"

# Relative to gateway-server/ (where the pytest commands run) so the printed
# one-liner is copy-pasteable as-is.
_GATEWAY_SERVER_ROOT = GOLDEN_DIR.parents[1]
UPDATE_HINT = "If intentional, refresh with UPDATE_GOLDEN=1 uv run pytest -m golden"

ALWAYS_WRITE_ENV = "GOLDEN_WRITE_LAST_RUN"


def last_run_dir_for(product: str) -> Path:
    """The product's own last-run folder, ``tests/golden/.last_run/<product>/``."""
    return LAST_RUN_ROOT / product


def always_write_requested() -> bool:
    """True when ``GOLDEN_WRITE_LAST_RUN`` asks every run to write its actuals."""
    return os.environ.get(ALWAYS_WRITE_ENV, "") not in ("", "0")


def clear_last_run(last_run_dir: Path) -> None:
    """Remove a last-run folder left by an earlier run, before a new run starts."""
    if last_run_dir.exists():
        shutil.rmtree(last_run_dir)


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(_GATEWAY_SERVER_ROOT))
    except ValueError:
        return str(path)


def git_diff_hint(master_dir: Path, last_run_dir: Path) -> str:
    """The ``git diff --no-index`` one-liner comparing a master with its last run."""
    return f"git diff --no-index {_display_path(master_dir)} {_display_path(last_run_dir)}"


def _dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False)


def write_last_run(artifacts: Mapping[str, Any], last_run_dir: Path) -> None:
    """Write each normalized actual artifact to ``<last_run_dir>/<name>.json``.

    The directory is recreated from scratch so a stale artifact from a prior
    failure can never leak into ``git diff --no-index``.
    """
    if last_run_dir.exists():
        shutil.rmtree(last_run_dir)
    last_run_dir.mkdir(parents=True)
    for name in sorted(artifacts):
        (last_run_dir / f"{name}.json").write_text(_dumps(artifacts[name]) + "\n", encoding="utf-8")


def require_last_run(last_run_dir: Path, artifact_names: Iterable[str], *, always_write: bool) -> None:
    """Fail unless an always-write run left exactly its artifacts in ``last_run_dir``.

    A comparison of two runs' folders is only as good as the folders: one
    that was never written, or still holds an artifact the run did not
    produce, would make ``diff -r`` compare the wrong things.
    """
    if not always_write:
        return
    expected = sorted(f"{name}.json" for name in artifact_names)
    found = sorted(path.name for path in last_run_dir.iterdir()) if last_run_dir.is_dir() else []
    if found != expected:
        pytest.fail(
            f"{ALWAYS_WRITE_ENV} is set, so {_display_path(last_run_dir)} must hold {expected} "
            f"after the run; it holds {found}",
            pytrace=False,
        )


def summarize_section(baseline: Any, current: Any) -> list[str]:
    """NEW / DRIFT / REMOVED lines for one artifact section.

    Keyed mappings get per-key attribution (the readable case); anything else
    degrades to a single whole-section DRIFT line.
    """
    if isinstance(baseline, Mapping) and isinstance(current, Mapping):
        lines: list[str] = []
        for key in current:
            if key not in baseline:
                lines.append(f"NEW key not in master: {key}")
            elif _dumps(current[key]) != _dumps(baseline[key]):
                lines.append(f"DRIFT: {key}")
        lines.extend(f"REMOVED key not in current run: {key}" for key in baseline if key not in current)
        return lines
    if _dumps(current) != _dumps(baseline):
        return ["DRIFT: <whole section>"]
    return []


def drift_report(
    master: Mapping[str, Any],
    actual: Mapping[str, Any],
    last_run_dir: Path,
    *,
    master_dir: Path,
    always_write: bool = False,
) -> str | None:
    """Compare normalized artifact sets; on drift, dump actuals and report.

    Returns ``None`` when the sets match exactly. Otherwise writes ``actual``
    to ``last_run_dir`` and returns the drift readout. With ``always_write``,
    ``actual`` is written whether or not it drifted. ``master_dir`` only
    names the master in the printed ``git diff`` line.
    """
    per_section: dict[str, list[str]] = {}
    for name in sorted(set(master) | set(actual)):
        if name not in master:
            per_section[name] = ["NEW artifact not in master"]
        elif name not in actual:
            per_section[name] = ["REMOVED artifact not in current run"]
        else:
            lines = summarize_section(master[name], actual[name])
            if lines:
                per_section[name] = lines
    if per_section or always_write:
        write_last_run(actual, last_run_dir)
    if not per_section:
        return None

    tally = " · ".join(f"{name}: {len(lines)} changed" for name, lines in per_section.items())
    body = [f"Golden-master drift detected — {tally}"]
    for name, lines in per_section.items():
        body.append(f"  {name}:")
        body.extend(f"    {line}" for line in lines)
    body.append(f"Full view: {git_diff_hint(master_dir, last_run_dir)}")
    body.append(UPDATE_HINT)
    return "\n".join(body)
