# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared fixtures for RolloutCoordinator tests."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.core.devices.records import NodeConfig
from src.core.firmware.use_cases.node_adapter import NodeSnapshot
from src.core.firmware.use_cases.rollout_coordinator import RolloutCoordinator
from src.core.firmware.use_cases.rollout_history_ring import RolloutHistoryRing
from src.core.shared.bulk_jobs.event_log import EventLog
from src.core.shared.clock import epoch
from src.infrastructure.tasks.supervised_task import SupervisedTaskSpawner
from src.mesh import ConnectionStatus
from src.mesh.features_desc import NODE_SET


def _seed_firmware_registry(
    device_id: str,
    *,
    node_data: dict[str, Any] | None = None,
) -> NodeRegistry:
    """Build a NodeRegistry for firmware-coordinator tests.

    ``node_data``, if provided, is merged into the node's ``node`` feature set
    (this is what sync_device_state reads for firmware progress)."""
    reg = NodeRegistry()
    node = reg.get_or_create(device_id)
    if node_data is not None:
        node.merge_feature_data(NODE_SET, node_data)
    # Model a node the gateway has just heard from: state sync only trusts data
    # newer than the last thing it commanded, so an unstamped node would read as
    # "has not reported since the commit".
    node.connectivity.last_seen = epoch()
    return reg


@pytest.fixture
def mock_db_session() -> Any:
    """Mock database session that remembers what was added.

    ``filter_by(...).first()`` resolves against rows passed to ``add()`` so a
    test can exercise the read-modify-write paths (stage approval, finalize)
    on a record the code under test created itself. Everything else stays a
    bare Mock, and ``query.return_value`` is left intact so tests can keep
    stubbing ``query.return_value.filter.return_value.all.return_value``.
    """
    session = Mock()
    added: list[Any] = []
    session.add = Mock(side_effect=added.append)

    query = session.query.return_value

    # Resolve against the criteria of the most recent filter_by() call rather
    # than returning a fresh Mock per call, so filter_by.return_value stays the
    # object tests assert on (e.g. .delete was called).
    def first_side_effect() -> Any:
        call = query.filter_by.call_args
        criteria: dict[str, Any] = dict(call.kwargs) if call else {}
        matches = [row for row in added if all(getattr(row, k, None) == v for k, v in criteria.items())]
        return matches[0] if matches else None

    query.filter_by.return_value.first = Mock(side_effect=first_side_effect)
    query.filter.return_value.all.return_value = []
    # Retained-rollout reads: .filter(...).order_by(...).all(). Defaults to no
    # finalized rows so a test that does not care about history is unaffected.
    query.filter.return_value.order_by.return_value.all.return_value = []
    query.filter.return_value.filter.return_value.order_by.return_value.all.return_value = []
    return session


@pytest.fixture
def mock_mesh_service() -> Any:
    """Mock MeshService backing canonical writes and feature data fallback.

    Each device_id maps to a cached mock node; tests can mutate node feature
    data via mesh_service.get_node(device_id).get_feature_set(...).data.
    """
    service = Mock()
    _node_cache: dict[str, Any] = {}

    def _build_node(device_id: str) -> Any:
        is_offline = device_id in ("offline-device", "offline-wp")
        node = Mock()
        node.online = not is_offline
        # set_device_properties checks `node.status != ConnectionStatus.ONLINE`
        node.status = ConnectionStatus.OFFLINE if is_offline else ConnectionStatus.ONLINE
        node_fs = Mock()
        node_fs.data = {
            "fwMainCur": 1.0,
            "fwMainSet": 1.0,
            "fwMainPct": 0,
            "fwCoprocCur": 2.0,
            "fwCoprocSet": 2.0,
            "fwCoprocPct": 0,
        }
        # get_feature_set returns the same backing dict so mutations persist
        node.get_feature_set = Mock(return_value=node_fs)
        node.get_feature_data = Mock(side_effect=lambda _name: node_fs.data)
        # A bare Mock() answers every predicate truthily, which would make the
        # rollout treat each node as expected-down (unpolled) and skip sync
        # entirely. Model a node that IS being polled; tests that want an
        # expected-down node override these two.
        node.is_poll_suppressed = Mock(return_value=False)
        node.is_expected_down = Mock(return_value=False)
        node.connectivity = SimpleNamespace(last_seen=epoch())
        return node

    def get_node_side_effect(device_id: Any) -> Any:
        if device_id == "missing-device":
            return None
        if device_id not in _node_cache:
            _node_cache[device_id] = _build_node(device_id)
        return _node_cache[device_id]

    service.get_node = Mock(side_effect=get_node_side_effect)
    # Default canonical write returns "queued" so trigger_processor_batch
    # advances proc_state to IN_PROGRESS.
    service.set_desired_property = Mock(return_value={"sync_status": "pending"})
    service.node_learned_sets = Mock(return_value={})  # the nodes run no application bundle
    service.node_learned_hints = Mock(return_value={})  # nor any spec hints
    service.request_expedited_poll = Mock()
    service.get_topology = AsyncMock(return_value=[])
    return service


@pytest.fixture
def mock_store() -> Any:
    """Mock Store with NodeConfig records mapping node_id -> device_id."""
    store = Mock()
    _configs: dict[str, Any] = {}

    def _build_config(node_id: str) -> NodeConfig:
        # Use node_id as device_id directly so tests can mutate the
        # mesh node by the same key they used to look up the node.
        return NodeConfig(
            node_id=node_id,
            device_id=node_id,
            name=node_id,
        )

    def store_get_side_effect(record_type: Any, key: Any) -> Any:
        # Honour the record type. The real Store keys by (type, key), and
        # production readers ask it for more than one type — returning a
        # NodeConfig for every type made this fake answer questions it
        # was never given data for.
        if record_type is not NodeConfig:
            return None
        if key == "missing-wp":
            return None
        if key not in _configs:
            _configs[key] = _build_config(key)
        return _configs[key]

    store.get = Mock(side_effect=store_get_side_effect)
    store.put = Mock()

    def store_get_all_side_effect(_record_type: Any) -> list[Any]:
        return list(_configs.values())

    store.get_all = Mock(side_effect=store_get_all_side_effect)
    return store


@pytest.fixture
def mock_node_service() -> Any:
    """Mock FirmwareNodeAdapter returning NodeSnapshot per node_id.

    Also exposes a backwards-compatible helper that returns a Mock with
    ``set_properties``, ``get_node``, and ``online`` attributes so legacy
    tests can mutate node feature data and assert on writes. The
    coordinator and orchestration code only ever call
    ``get_node_by_id`` — the legacy attributes on the returned mock
    are for tests that still poke at the node directly.
    """
    service = Mock()
    _node_cache: dict[str, Any] = {}

    def get_node_side_effect(node_id: Any) -> Any:
        if node_id == "missing-wp":
            return None
        if node_id in _node_cache:
            return _node_cache[node_id]

        is_offline = node_id == "offline-wp"
        snapshot = NodeSnapshot(
            node_id=node_id,
            device_id=node_id,
            online=not is_offline,
        )
        # Wrap in a Mock so legacy tests can attach .set_properties /
        # .get_node attrs without the frozen-dataclass barrier. The
        # snapshot's three real fields are mirrored so the orchestration
        # code (which only reads node_id/device_id/online) still works.
        wrapped = Mock(spec_set=None)
        wrapped.node_id = snapshot.node_id
        wrapped.device_id = snapshot.device_id
        wrapped.online = snapshot.online

        node = Mock()
        node_fs = Mock()
        node_fs.data = {
            "fwMainCur": 1.0,
            "fwMainSet": 1.0,
            "fwMainPct": 0,
            "fwCoprocCur": 2.0,
            "fwCoprocSet": 2.0,
            "fwCoprocPct": 0,
        }
        node.get_feature_set = Mock(return_value=node_fs)
        node.get_feature_data = Mock(side_effect=lambda _name: node_fs.data)
        node.is_poll_suppressed = Mock(return_value=False)
        node.is_expected_down = Mock(return_value=False)
        node.connectivity = SimpleNamespace(last_seen=epoch())
        wrapped.get_node = Mock(return_value=node)
        wrapped.set_properties = Mock(return_value={"status": "queued", "applied_properties": {}})

        _node_cache[node_id] = wrapped
        return wrapped

    service.get_node_by_id = Mock(side_effect=get_node_side_effect)
    return service


@pytest.fixture
def mock_event_log() -> Any:
    """Lightweight in-memory event log."""
    return EventLog()


@pytest.fixture
def mock_history_ring() -> RolloutHistoryRing:
    """Small in-memory history ring for tests."""
    return RolloutHistoryRing(max_entries=10)


#: Nodes the coordinator fixtures serve. The registry is seeded for all of
#: them because a gateway that is legitimately triggering a rollout has polled
#: its fleet — an empty registry models the seconds after a restart, and the
#: trigger path now (correctly) declines to act there.
_SEEDED_NODES = ("wp1", "wp2", "wp3", "wp4", "wp5", "wp-live", "wp-ok", "wp-bad", "offline-wp")

#: Versions deliberately *behind* the targets tests roll out (main 1.5,
#: coproc 2.5), so a seeded device reads as needing the update rather than as
#: already on target.
_SEEDED_NODE_DATA = {"fwMainCur": 1.0, "fwMainPct": 0, "fwCoprocCur": 2.0, "fwCoprocPct": 0}


@pytest.fixture
def firmware_node_registry() -> NodeRegistry:
    """A NodeRegistry that knows the fleet, as a running gateway's does.

    ``NodeRegistry`` is populated only by poll ingest and has no database
    hydration, so an empty one is not a neutral default — it is specifically the
    state a gateway is in before its first poll completes. Tests that want that
    state should build it explicitly (see ``test_readability_guard.py``).
    """
    reg = NodeRegistry()
    for node_id in _SEEDED_NODES:
        node = reg.get_or_create(node_id)
        node.merge_feature_data(NODE_SET, dict(_SEEDED_NODE_DATA))
        node.connectivity.last_seen = epoch()
    return reg


@pytest.fixture
def coordinator(
    mock_db_session: Any,
    mock_node_service: Any,
    mock_event_log: Any,
    mock_history_ring: RolloutHistoryRing,
    mock_store: Any,
    mock_mesh_service: Any,
    firmware_node_registry: NodeRegistry,
    tmp_path: Path,
) -> Any:
    """Create RolloutCoordinator instance wired with the new constructor args."""
    return RolloutCoordinator(
        db=mock_db_session,
        node_adapter=mock_node_service,
        event_log=mock_event_log,
        history_ring=mock_history_ring,
        settings_path=tmp_path / "firmware_settings.json",
        spawner=SupervisedTaskSpawner(component="firmware"),
        store=mock_store,
        mesh_service=mock_mesh_service,
        node_registry=firmware_node_registry,
    )
