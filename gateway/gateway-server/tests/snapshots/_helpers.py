# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared helpers for the baseline snapshot tests."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from fastapi import FastAPI

# Field names whose values vary per test run (timestamps, request IDs,
# version strings, MAC-derived identifiers). Snapshot comparison replaces
# these with a sentinel before diff; a product adds its own fields by passing
# a wider set to ``mask_volatile``.
VOLATILE_KEYS = frozenset(
    {
        "timestamp",
        "lastMeshPoll",
        "lastPollAt",
        "lastSeenAt",
        "lastUpdatedAt",
        "uptime",
        "uptimeSeconds",
        "swVersion",
        "version",
        # The framework's version on the version probe; it moves with every release as version does.
        "coreVersion",
        "gatewayId",
        "requestId",
        "createdAt",
        "updatedAt",
        "commissionedAt",
        "calibratedAt",
        # Firmware file mtime — varies per test run since the mock firmware
        # files are created during test bootstrap.
        "uploadedAt",
        # Mock firmware files use tempfile-derived names that change per run.
        "filename",
        # System metrics (cpu, memory, disk) reflect real host state at test time.
        "cpuUsage",
        "memoryUsage",
        "diskUsage",
        "networkLatency",
    }
)

VOLATILE_SENTINEL = "__VOLATILE__"

SNAPSHOT_DIR = Path(__file__).parent


def _build_demo_app() -> FastAPI:
    """Compose the demo product's app.

    The demo composition root (``src/composition/demo.py``) mounts the core
    baseline and the demo's own packs. The import is lazy so the snapshot env
    overrides and mock-mesh patches are in effect before the demo root (which
    imports ``src.app``) is first imported (see the ``snapshot_client``
    fixture). Its ``demo.openapi.json`` is the surface the demo web shell's
    client is generated from.
    """
    from src.composition.demo import create_app, packs
    from src.composition.pack_registries import reset_to

    # A test process holds the registries of the product its tests default to:
    # the device kinds, whose flags become the list routes' query parameters,
    # among them. A demo gateway holds only the demo's packs', so the app is
    # built from those.
    reset_to(packs())
    return create_app()


# Product id -> composition-root app builder. Each product serializes its own
# app to ``{product}.openapi.json``: the reference application's here. This is
# an extension point: a repository that includes the framework may register
# products here from its snapshot conftest, writing their snapshots to its own
# folder; a single ``UPDATE_SNAPSHOTS=1`` run then refreshes every product's
# snapshot at once.
PRODUCT_APPS: dict[str, Callable[[], FastAPI]] = {
    "demo": _build_demo_app,
}


def snapshot_path(product: str, folder: Path = SNAPSHOT_DIR) -> Path:
    """Path to a product's OpenAPI snapshot (``{product}.openapi.json``) in *folder*.

    The framework's own snapshots are here; a repository that includes the
    framework passes the folder its own snapshots are committed in.
    """
    return folder / f"{product}.openapi.json"


# Env overrides reused across all snapshot tests. Mirrors the e2e harness so
# the snapshot environment is byte-identical to the regression baseline.
ENV_OVERRIDES: dict[str, str] = {
    "DEV_USE_MOCK_FIRMWARE": "true",
    "DEV_DISABLE_AUTH": "true",
    "DEV_ENABLE_DEV_ENDPOINTS": "true",
    "MESH_AUTO_START_LOOPS": "false",
    "DB_URL": "sqlite://",
    "MESH_UDP_PORT": "2113",
    "MESH_COAP_PORT": "5683",
}


def mask_volatile(obj: Any, keys: frozenset[str] = VOLATILE_KEYS) -> Any:
    """Recursively replace volatile field values with VOLATILE_SENTINEL.

    Walks dicts and lists; leaves scalars untouched. Useful for comparing
    response bodies whose structure is stable but values change per run.
    """
    if isinstance(obj, Mapping):
        return {k: VOLATILE_SENTINEL if k in keys else mask_volatile(v, keys) for k, v in obj.items()}
    if isinstance(obj, list):
        return [mask_volatile(v, keys) for v in obj]
    return obj


def normalize(obj: Any, keys: frozenset[str] = VOLATILE_KEYS) -> str:
    """Deterministic JSON: sort keys, indent for readable diffs, mask volatile."""
    return json.dumps(mask_volatile(obj, keys), sort_keys=True, indent=2)


def assert_matches_snapshot(current: Any, baseline: Any, label: str) -> None:
    """Compare two dicts after masking volatile keys and normalizing key order."""
    current_norm = normalize(current)
    baseline_norm = normalize(baseline)
    assert current_norm == baseline_norm, (
        f"Snapshot drift for {label}.\nRun with UPDATE_SNAPSHOTS=1 to refresh the baseline if intentional."
    )


def write_snapshot(path: Path, data: Any) -> None:
    """Write a snapshot file in deterministic format."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def should_update() -> bool:
    """True when UPDATE_SNAPSHOTS=1 in the environment."""
    return os.environ.get("UPDATE_SNAPSHOTS") == "1"


def require_snapshot(path: Path) -> None:
    """Fail the test unless the committed snapshot at ``path`` exists.

    A snapshot is written only when ``UPDATE_SNAPSHOTS=1`` asks for it. These
    tests used to write a missing file and skip, so a deleted or moved
    snapshot turned its own gate into a green skip and recreated the baseline
    from whatever the code did at that moment. A large file move must not be
    able to pass that way, so a missing baseline is a failure like any drift.
    """
    if not path.exists():
        pytest.fail(
            f"Snapshot {path.name} is missing from {path.parent}. Snapshots are written "
            "only on request: capture it with UPDATE_SNAPSHOTS=1, review it, and commit it.",
            pytrace=False,
        )
