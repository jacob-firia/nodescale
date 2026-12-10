# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The reference application's golden-master gate: its own parity oracle.

The golden captures the reference application (``src.composition.demo``) on
the ``demo_default`` scenario with the framework's golden kit — ``_capture``'s
recorder and realtime-loop neutralizer, ``_normalize``, ``_diff``, and
``_master``'s packs classifier, wall-clock pinning and manifest helpers — and
adds what is its own: booting the reference application, driving its act
script (``_acts.DEMO_ACTS``), and the ``master-demo/`` master. Any other
product's golden uses the same kit on its own scenario.

Three env-selected modes, run as ``uv run pytest -m golden`` (or by file):

- **default** — capture, normalize, packs-tag, exact-compare against
  ``master-demo/*.json``; on mismatch delegate the readout + ``.last_run/demo/`` dump
  to ``_diff``.
- **``UPDATE_GOLDEN=1``** — recapture and rewrite ``master-demo/`` + manifest.
  Never ``UPDATE_SNAPSHOTS``, so refreshing the API-shape snapshots can never
  silently refresh the behavioral oracle.
- **``GOLDEN_CHECK_REPRO=1``** — run the capture twice in-process and diff the two
  normalized sets; no master needed. The repro count chosen for the
  authoritative capture is recorded in the manifest.

The reference application serves core routes only, so **every** corpus entry
classifies ``packs == ["core"]``: a route a pack adds appearing in its corpus is
a hard failure (asserted on every capture), not a tag.

On-disk shape note: ``master-demo/api_corpus.json`` is a JSON **list** of entries
(each carrying its corpus key + ``packs``), not a key->entry
mapping — so the packs:['core'] invariant is machine-checkable over a flat list.
The list<->mapping conversion lives at the disk boundary only; capture, normalize,
and compare all run on the granular key->entry mapping.
"""

from __future__ import annotations

import contextlib
import json
import platform
import random
from typing import TYPE_CHECKING, Any

import pytest

from tests.e2e._harness import E2EHarness
from tests.golden._acts import DEMO_OPENAPI_SNAPSHOT_PATH, run_demo_capture
from tests.golden._diff import (
    GOLDEN_DIR,
    UPDATE_HINT,
    _dumps,
    always_write_requested,
    clear_last_run,
    drift_report,
    last_run_dir_for,
    require_last_run,
)

# The golden kit both products share (the packs classifier, the wall-clock
# pins, the manifest helpers).
from tests.golden._master import (
    _capture_now,
    _data_model_sha256,
    _env_flag,
    _first_output_line,
    _pin_mock_wallclocks,
    _sha256,
    tag_packs,
)
from tests.golden._normalize import normalize_artifacts

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from datetime import datetime

    from fastapi import FastAPI

pytestmark = pytest.mark.golden

_GATEWAY_SERVER_ROOT = GOLDEN_DIR.parents[1]  # tests/golden -> gateway-server
MASTER_DEMO_DIR = _GATEWAY_SERVER_ROOT / "tests" / "golden" / "master-demo"
MANIFEST_PATH = MASTER_DEMO_DIR / "manifest.json"

DEMO_SCENARIO_PATH = (
    _GATEWAY_SERVER_ROOT / "src" / "simulation" / "mock" / "scenarios" / "builtin" / "demo_default.yaml"
)

ARTIFACT_NAMES = ("api_corpus", "db_end_state")
# 2: only what a reader of this tree can check (content digests, prose lineage).
MANIFEST_SCHEMA_VERSION = 2
LINEAGE_FIELDS = frozenset({"entry", "note"})  # what moved, and why
DEMO_ACT_SCRIPT_VERSION = 1  # bump when _acts.DEMO_ACTS changes the demo script

# GOLDEN_CHECK_REPRO does two in-process captures per invocation; the authoritative
# capture was gated on this many clean invocations (twice-clean at least).
# Recorded in the manifest for provenance.
REPRO_GATE_RUNS = 2


# ── Demo composition: boot src.composition.demo, then restore the default ──


@contextlib.contextmanager
def _demo_composition() -> Iterator[Callable[[], FastAPI]]:
    """Compose the demo product for the duration of a capture, reversibly.

    Yields the app builder to hand the E2E harness as its ``app_factory``. The
    harness boots the test product unless told otherwise, and ``NodeFactory``
    is composed for the default test packs, so two things must change for a
    demo capture, exactly as ``src.composition.demo.create_app`` arranges them:

    * ``NodeFactory.compose(packs=demo_packs())`` **before** the harness
      builds its mock fleet (node creation runs in ``E2EHarness.start()`` before
      app boot), so ``demo_default.yaml`` resolves against the demo's template
      registry — another pack's template would fail loud, and the demo-range
      envsensor still resolves (it rides the core baseline).
    * the yielded builder composes ``create_app(packs=demo_packs())`` (core
      baseline plus the demo pack's env-sensor device kind and the demo's
      modules) on every boot in this capture — including the D6 gateway
      restart — so another pack's routes 404 by construction.

    On exit ``NodeFactory`` is reset so the process-global template registry
    re-arms its default compose — critical for ``-m golden``, where another
    product's golden may share this registry and must keep building its fleet
    byte-identically.
    """
    from src.app import create_app
    from src.composition.demo import packs as demo_packs
    from src.simulation.mock.scenarios.factory import NodeFactory

    NodeFactory.compose(packs=demo_packs())
    try:
        # Fresh registrations on every boot: a pack's state (a broker session
        # its state_inits opened, say) is stopped with the app that held it.
        yield lambda: create_app(packs=demo_packs())
    finally:
        NodeFactory.reset_templates()


async def _capture_normalized_demo(wall_now: datetime) -> dict[str, Any]:
    """One full demo capture cycle -> normalized, packs-tagged artifact set.

    ``wall_now`` is the frozen capture day (the demo master manifest's
    ``captured_at``) threaded into ``_pin_mock_wallclocks``, so the corpus's
    calendar-dated entries are pinned to the capture day.

    Owns the whole lifecycle (rather than a fixture) so GOLDEN_CHECK_REPRO's two
    back-to-back captures are exactly symmetric — the RNG re-seeded, mock
    wall-clocks pinned, and the demo product composed before EVERY capture, making
    runs order-independent within a pytest session."""
    from src.simulation.sim_random import reseed_simulation

    random.seed(0)
    # The mock fleet draws from ``sim_rng``, not from ``random``, so this second
    # reseed is what
    # actually makes a capture independent of how many captures preceded it.
    reseed_simulation()

    with _pin_mock_wallclocks(wall_now), _demo_composition() as demo_app_factory:
        harness = E2EHarness(use_test_clock=True, scenario="demo_default", app_factory=demo_app_factory)
        await harness.start()
        try:
            raw = await run_demo_capture(harness)
        finally:
            await harness.shutdown()

    normalized = normalize_artifacts(raw)
    tag_packs(normalized["api_corpus"])

    # Hard invariant: the demo corpus derives from the demo product's OWN
    # surface, so a pack's route appearing is a failure, not a tag.
    offenders = {key: entry["packs"] for key, entry in normalized["api_corpus"].items() if entry["packs"] != ["core"]}
    assert not offenders, f"demo golden corpus has non-core entries: {offenders}"

    return normalized


# ── api_corpus <-> on-disk entries-list ─────────────────


def _corpus_to_entries(corpus: dict[str, Any]) -> list[dict[str, Any]]:
    """Key->entry mapping to a sorted list of ``{corpus_key, path, status, body,
    packs}`` entries — the on-disk shape the packs:['core'] invariant is checked
    over (a flat list, each element carrying its own ``packs``)."""
    return [{"corpus_key": key, **corpus[key]} for key in sorted(corpus)]


def _corpus_from_entries(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Inverse of :func:`_corpus_to_entries` — rebuild the granular key->entry
    mapping the normalizer / diff operate on."""
    return {entry["corpus_key"]: {k: v for k, v in entry.items() if k != "corpus_key"} for entry in entries}


# ── Provenance manifest ──────────────────────────────────────────────────────


def _build_demo_manifest(captured_at: datetime) -> dict[str, Any]:
    """The manifest for the artifacts just written to ``MASTER_DEMO_DIR``.

    Every digest is over a file in this tree, so anyone holding it can check
    them. No commit id: a reader of another copy may have no way to look one up.
    """
    lineage: list[Any] = []
    if MANIFEST_PATH.exists():
        # Lineage entries are authored by humans at refresh time — carry forward.
        lineage = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")).get("lineage", [])
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "product": "demo",
        # The instant the capture's calendar reads were pinned to — recorded so
        # the next run re-anchors identically. A refresh carries it forward.
        "captured_at": captured_at.isoformat(),
        "platform": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cc": _first_output_line("cc", "--version"),
            "cmake": _first_output_line("cmake", "--version"),
        },
        "features_desc_sha256": _data_model_sha256(pack_fragments=False),
        "openapi_snapshot_sha256": _sha256(DEMO_OPENAPI_SNAPSHOT_PATH),
        "scenario_sha256": _sha256(DEMO_SCENARIO_PATH),
        "act_script_version": DEMO_ACT_SCRIPT_VERSION,
        "repro_gate_runs": REPRO_GATE_RUNS,
        "artifact_sha256": {name: _sha256(MASTER_DEMO_DIR / f"{name}.json") for name in ARTIFACT_NAMES},
        "lineage": lineage,
    }


def _write_demo_master(artifacts: dict[str, Any], captured_at: datetime) -> None:
    MASTER_DEMO_DIR.mkdir(parents=True, exist_ok=True)
    # api_corpus lands as the entries-list on-disk shape; db_end_state keeps its
    # natural mapping form.
    (MASTER_DEMO_DIR / "api_corpus.json").write_text(
        _dumps(_corpus_to_entries(artifacts["api_corpus"])) + "\n", encoding="utf-8"
    )
    (MASTER_DEMO_DIR / "db_end_state.json").write_text(_dumps(artifacts["db_end_state"]) + "\n", encoding="utf-8")
    # After the artifacts, whose digests it records; it reads the lineage from
    # the manifest it replaces.
    manifest = _build_demo_manifest(captured_at)
    MANIFEST_PATH.write_text(_dumps(manifest) + "\n", encoding="utf-8")


def _check_demo_manifest_provenance() -> None:
    """Fail loud-and-targeted when the data model or the demo API surface changed
    without a demo-golden refresh, or the artifacts are not the ones the
    manifest describes (edited by hand, or left behind by a partial refresh)."""
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        pytest.fail(
            f"demo golden manifest schema_version {manifest.get('schema_version')!r} != "
            f"{MANIFEST_SCHEMA_VERSION} — re-capture: {UPDATE_HINT}"
        )
    odd = [entry for entry in manifest.get("lineage", []) if set(entry) != LINEAGE_FIELDS]
    if odd:
        pytest.fail(f"demo golden lineage entries must hold only {sorted(LINEAGE_FIELDS)}: {odd}")
    recorded_artifacts = manifest.get("artifact_sha256") or {}
    stale = [
        name for name in ARTIFACT_NAMES if recorded_artifacts.get(name) != _sha256(MASTER_DEMO_DIR / f"{name}.json")
    ]
    if stale:
        pytest.fail(
            f"demo golden {', '.join(stale)} differ from the digests the manifest records — "
            f"regenerate, never edit by hand. {UPDATE_HINT}"
        )
    drifted = [
        label
        for label, current, recorded in (
            (
                "data model (src/mesh/features_desc.py + its core and demo fragments)",
                _data_model_sha256(pack_fragments=False),
                manifest.get("features_desc_sha256"),
            ),
            (
                "demo API surface (tests/snapshots/demo.openapi.json)",
                _sha256(DEMO_OPENAPI_SNAPSHOT_PATH),
                manifest.get("openapi_snapshot_sha256"),
            ),
        )
        if recorded != current
    ]
    if drifted:
        pytest.fail(
            f"{' and '.join(drifted)} changed without a demo-golden refresh — "
            f"review the behavioral impact, then refresh in the SAME commit. {UPDATE_HINT}"
        )


def _load_demo_master() -> dict[str, Any]:
    missing = [name for name in (*ARTIFACT_NAMES, "manifest") if not (MASTER_DEMO_DIR / f"{name}.json").exists()]
    if missing:
        pytest.fail(
            f"no demo golden master for {missing} under tests/golden/master-demo/ — capture one first: {UPDATE_HINT}"
        )
    return {
        "api_corpus": _corpus_from_entries(
            json.loads((MASTER_DEMO_DIR / "api_corpus.json").read_text(encoding="utf-8"))
        ),
        "db_end_state": json.loads((MASTER_DEMO_DIR / "db_end_state.json").read_text(encoding="utf-8")),
    }


# ── The gate ─────────────────────────────────────────────────────────────────


LAST_RUN_DIR = last_run_dir_for("demo")


async def test_golden_master_demo() -> None:
    clear_last_run(LAST_RUN_DIR)
    always_write = always_write_requested()

    if _env_flag("GOLDEN_CHECK_REPRO"):
        wall_now = _capture_now(MANIFEST_PATH)
        first = await _capture_normalized_demo(wall_now)
        second = await _capture_normalized_demo(wall_now)
        report = drift_report(first, second, LAST_RUN_DIR, master_dir=MASTER_DEMO_DIR, always_write=always_write)
        assert report is None, (
            f"demo capture is NOT reproducible (two in-process runs diverged; "
            f".last_run/demo/ holds the second run):\n{report}"
        )
        require_last_run(LAST_RUN_DIR, ARTIFACT_NAMES, always_write=always_write)
        return

    if _env_flag("UPDATE_GOLDEN"):
        # A refresh keeps the master's capture day (captured_at), as the compare
        # does, so a recapture of unchanged code writes identical files. Only a
        # first-ever capture, with no manifest yet, takes today and records it.
        wall_now = _capture_now(MANIFEST_PATH)
        _write_demo_master(await _capture_normalized_demo(wall_now), wall_now)
        pytest.skip(f"Demo golden master written to {MASTER_DEMO_DIR}")

    master = _load_demo_master()
    _check_demo_manifest_provenance()
    actual = await _capture_normalized_demo(_capture_now(MANIFEST_PATH))
    report = drift_report(master, actual, LAST_RUN_DIR, master_dir=MASTER_DEMO_DIR, always_write=always_write)
    require_last_run(LAST_RUN_DIR, ARTIFACT_NAMES, always_write=always_write)
    assert report is None, f"\n{report}"
