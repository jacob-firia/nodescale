# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The featSets prune and a node running a learned bundle (feature_mask_prune_handler.py).

The decoder fills a set learned from the bundle a node runs; the prune reads the
node's featSets through the same learned sets, so that data is kept poll after
poll. When the node moves to a version whose schema lacks a property, the
property leaves the twin.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.use_cases.handlers.feature_mask_prune_handler import make_feature_mask_prune_handler
from src.core.firmware.constants import AppState
from src.core.firmware.learned.service import LearnedSchemaService
from src.core.firmware.rules.bundle_schemas import parse_schema_v1
from src.mesh import features_desc
from src.mesh.codec import decode_inbound_partial, node_schema
from src.mesh.features_desc import NODE_SET
from tests.fixtures.app_schemas import MYSET_KEY, myapp_bundle, myset_blob
from tests.fixtures.learned_schema_repo import InMemoryLearnedSchemaRepo

pytestmark = pytest.mark.unit

FULL = features_desc.get_registry()
APP = FULL.features["app"]
NODE_FEATURE_SET = FULL.features[NODE_SET]


def _key(fs: Any, name: str) -> int:
    prop = fs.get_prop_by_name(name)
    assert prop is not None
    return int(prop.key)


def _service() -> tuple[LearnedSchemaService, dict[str, str]]:
    """myapp 1.0.0 and 2.0.0 (2.0.0 adds dew_point) kept; version -> app.hash."""
    repo = InMemoryLearnedSchemaRepo()
    svc = LearnedSchemaService(repo, FULL)
    assert svc.add_bundle(myapp_bundle("1.0.0"), "myapp-1.0.0.fpk") == 1
    assert svc.add_bundle(myapp_bundle("2.0.0", extra=True), "myapp-2.0.0.fpk") == 1
    return svc, {b.version: sha[:16] for sha, b in repo.bundles.items()}


def _app_wire(h: str) -> dict[int, Any]:
    return {_key(APP, "hash"): h, _key(APP, "sta"): int(AppState.ACTIVE), _key(APP, "pack"): "myapp"}


def _myset_names() -> dict[str, int]:
    return {p.name: p.key for p in parse_schema_v1(myset_blob()).props}


def _poll(device_id: str) -> PollResult:
    conn = ConnectivityInfo(status="online", poll_count=1, response_count=1, failed_polls=0, last_seen=1000.0, uri=None)
    return PollResult(device_id=device_id, success=True, raw_data={}, reason=None, connectivity=conn)


def _ingest(nodes: NodeRegistry, device_id: str, svc: LearnedSchemaService, wire: dict[int, Any], handler: Any) -> None:
    """What a poll does to the twin: decode against the twin, merge, then the prune handler."""
    node = nodes.get_or_create(device_id)
    prior = {name: node.get_feature_data(name) or {} for name in node.feature_set_names}
    decoded = decode_inbound_partial(wire, prior_state=prior, schema=node_schema(wire, prior, svc)).decoded
    for name, props in decoded.items():
        node.merge_feature_data(name, props)
    store = MagicMock()
    store.query.return_value = []
    handler(store, _poll(device_id))


def _report(h: str, props: dict[int, Any]) -> dict[int, Any]:
    feat_sets = [1, APP.key, MYSET_KEY]
    return {1: {_key(NODE_FEATURE_SET, "featSets"): feat_sets}, APP.key: _app_wire(h), MYSET_KEY: props}


def test_learned_data_survives_repeated_polls() -> None:
    svc, hashes = _service()
    nodes = NodeRegistry()
    handler = make_feature_mask_prune_handler(nodes, MagicMock(), svc.sets_for)
    names = _myset_names()
    temp = next(iter(names))
    for i in range(3):
        _ingest(nodes, "N1", svc, _report(hashes["1.0.0"], {names[temp]: 20.0 + i}), handler)
        node = nodes.get("N1")
        assert node is not None
        assert "myset" in node.feature_set_names
        assert node.get_feature_data("myset") == {temp: 20.0 + i}


def test_without_the_learned_sets_the_prune_would_drop_them() -> None:
    """The coupling the resolver exists for: decode and the featSets prune read the same sets."""
    svc, hashes = _service()
    nodes = NodeRegistry()
    handler = make_feature_mask_prune_handler(nodes, MagicMock())
    names = _myset_names()
    _ingest(nodes, "N1", svc, _report(hashes["1.0.0"], {names[next(iter(names))]: 20.0}), handler)
    node = nodes.get("N1")
    assert node is not None
    assert "myset" not in node.feature_set_names


def test_a_property_the_new_bundle_lacks_is_dropped() -> None:
    svc, hashes = _service()
    nodes = NodeRegistry()
    handler = make_feature_mask_prune_handler(nodes, MagicMock(), svc.sets_for)
    names = _myset_names()
    temp = next(iter(names))
    _ingest(nodes, "N1", svc, _report(hashes["2.0.0"], {names[temp]: 20.0, 11: 9.25}), handler)
    node = nodes.get("N1")
    assert node is not None
    assert node.get_feature_data("myset") == {temp: 20.0, "dew_point": 9.25}

    _ingest(nodes, "N1", svc, _report(hashes["1.0.0"], {names[temp]: 21.0}), handler)  # rolled back
    assert node.get_feature_data("myset") == {temp: 21.0}
