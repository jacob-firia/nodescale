# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The core's hot routes are its own, and a product's are the core's followed by its packs'.

A pack that serves polled routes lists them in a manifest of its own and names
it in its registration (``PackRegistration.hot_routes``), so the core's list
names only routes the core serves: every entry is a GET of the reference
application's API description.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.api.hot_routes import MANIFEST_PATH, CostClass, load_hot_routes, manifest_paths
from src.composition.contract import PackRegistration

pytestmark = pytest.mark.unit

DEMO_OPENAPI = Path(__file__).resolve().parents[3] / "tests" / "snapshots" / "demo.openapi.json"


def _manifest(tmp_path: Path, name: str, path: str) -> Path:
    file = tmp_path / name
    route = {"method": "GET", "path": path, "cost": "constant", "servedBy": "x", "reason": "Fixed."}
    file.write_text(json.dumps({"routes": [route]}))
    return file


def test_every_core_entry_is_a_get_the_reference_application_serves() -> None:
    paths = json.loads(DEMO_OPENAPI.read_text())["paths"]
    gets = {path for path, ops in paths.items() if "get" in ops}
    unknown = [r.key for r in load_hot_routes() if r.method != "GET" or r.path not in gets]
    assert not unknown, f"core hot routes the reference application does not serve: {unknown}"


def test_a_product_reads_the_core_manifest_then_each_pack_one(tmp_path: Path) -> None:
    first = _manifest(tmp_path, "first.json", "/api/v1/first")
    second = _manifest(tmp_path, "second.json", "/api/v1/second")
    packs = [
        PackRegistration(id="a", hot_routes=first),
        PackRegistration(id="none"),
        PackRegistration(id="b", hot_routes=second),
    ]

    assert manifest_paths(packs) == (MANIFEST_PATH, first, second)
    routes = load_hot_routes(manifest_paths(packs))
    assert [r.path for r in routes[-2:]] == ["/api/v1/first", "/api/v1/second"]
    assert routes[:-2] == load_hot_routes()
    assert routes[-1].cost is CostClass.CONSTANT


def test_with_no_pack_manifest_the_product_reads_the_core_one() -> None:
    assert manifest_paths([PackRegistration(id="none")]) == (MANIFEST_PATH,)
    assert manifest_paths() == (MANIFEST_PATH,)
