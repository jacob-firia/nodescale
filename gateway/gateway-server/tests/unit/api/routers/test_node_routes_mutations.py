# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the node mutation routes.

Three groups: PUT /nodes/{id}/properties' typed source, which
replaced a free-string ``source`` with required ``sourceKind`` +
``sourceSubsystem`` fields; that same route's refusal to carry
``node.commissioned``; and PATCH /nodes/{id}/commissioned
the in-service toggle.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_audit_log_repo, get_mesh_service, get_node_registry
from src.core.devices.records import NodeConfig
from src.core.devices.schemas.commands_responses import SetDevicePropertiesResponse
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.store import get_store
from src.infrastructure.store.store import Store
from src.mesh.features_desc import NODE_SET
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit

_WP_ID = "node-1"
_DEVICE_ID = "AA:BB:CC:DD:EE:FF"
_PATCH_TARGET = "src.api.routers.node_routes_mutations.set_device_properties"
# The real setter's own device write — patched so the toggle tests exercise
# the route and the setter for real, without a mesh.
_SETTER_DEVICE_WRITE = "src.core.devices.use_cases.commands.set_commissioned.set_device_properties"


def _build_store() -> Store:
    store = Store()
    store.register(NodeConfig)
    store.put(
        NodeConfig,
        _WP_ID,
        NodeConfig(node_id=_WP_ID, device_id=_DEVICE_ID, name=_WP_ID),
        source="test_setup",
    )
    return store


def _node(device_type: str, feature_sets: dict[str, Any]) -> MagicMock:
    """A polled node reporting a role. ``resolve_device`` reads exactly these."""
    node = MagicMock()
    node.device_type = device_type
    node.feature_set_names = sorted(feature_sets)
    node.get_all_feature_data.return_value = feature_sets
    node.connectivity = MagicMock(
        status="online",
        poll_count=1,
        response_count=1,
        failed_polls=0,
        last_seen=1_700_000_000.0,
        uri=None,
    )
    return node


def _registry(node: MagicMock | None) -> MagicMock:
    registry = MagicMock()
    registry.get.return_value = node
    return registry


def _make_app(store: Store, node_registry: MagicMock | None = None, audit_log: MagicMock | None = None) -> FastAPI:
    from fastapi import APIRouter

    from src.api.routers.node_routes_mutations import router as mutations_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    nodes_router = APIRouter(prefix="/api/v1/nodes")
    nodes_router.include_router(mutations_router)
    app.include_router(nodes_router)
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_mesh_service] = lambda: MagicMock()
    app.dependency_overrides[get_node_registry] = lambda: node_registry or _registry(None)
    app.dependency_overrides[get_audit_log_repo] = lambda: audit_log or MagicMock()
    return app


def _ok_response() -> SetDevicePropertiesResponse:
    return SetDevicePropertiesResponse(
        status="queued",
        applied_properties={"envsns": {"temp_high": 40.0}},
        failed_properties={},
        sync_states=None,
    )


class TestPutPropertiesInvalidIsAnError:
    """An invalid property is a bad request, not a state.

    A delivery refusal ("device is offline") stays a 200 — the pending model
    owns it and will deliver on reconnect. An unknown property name, a wrong
    type, or a write to a read-only property is deliverable by nobody, so
    letting it ride inside a 200 leaves a caller believing a write is in flight
    that will never happen.
    """

    def _client(self) -> TestClient:
        return TestClient(_make_app(_build_store()))

    def _body(self) -> dict[str, object]:
        return {
            "properties": {"envsns": {"nosuchProp": 1}},
            "sourceKind": "operator",
            "sourceSubsystem": "operator.site_ops",
        }

    def test_invalid_property_is_422(self) -> None:
        result = SetDevicePropertiesResponse(
            status="invalid",
            applied_properties={},
            failed_properties={"envsns": ["nosuchProp: unknown property"]},
            invalid_properties={"envsns": ["nosuchProp: unknown property"]},
            sync_states=None,
        )
        with patch(_PATCH_TARGET, return_value=result):
            response = self._client().put(f"/api/v1/nodes/{_WP_ID}/properties", json=self._body())

        assert response.status_code == 422
        problem = response.json()
        assert problem["type"] == "urn:problem-type:invalid-property-write"
        assert "nosuchProp" in problem["detail"]

    def test_partially_invalid_batch_is_also_422(self) -> None:
        """A typo in one property must not quietly apply the other three. The
        caller gets told, rather than discovering it from a convergence check
        that never mentions the property it dropped."""
        result = SetDevicePropertiesResponse(
            status="partial",
            applied_properties={"envsns": {"temp_high": 40.0}},
            failed_properties={"envsns": ["nosuchProp: unknown property"]},
            invalid_properties={"envsns": ["nosuchProp: unknown property"]},
            sync_states=None,
        )
        with patch(_PATCH_TARGET, return_value=result):
            response = self._client().put(f"/api/v1/nodes/{_WP_ID}/properties", json=self._body())

        assert response.status_code == 422

    def test_offline_refusal_stays_200(self) -> None:
        """The distinction the whole change rests on: not-delivered-yet is not
        not-deliverable."""
        result = SetDevicePropertiesResponse(
            status="failed",
            applied_properties={},
            failed_properties={"envsns": ["temp_high: Not delivered — device is offline"]},
            invalid_properties={},
            sync_states=None,
        )
        with patch(_PATCH_TARGET, return_value=result):
            response = self._client().put(f"/api/v1/nodes/{_WP_ID}/properties", json=self._body())

        assert response.status_code == 200
        assert response.json()["data"]["status"] == "failed"


class TestPutPropertiesTypedSource:
    """The new body shape requires sourceKind + sourceSubsystem."""

    def test_typed_source_accepted(self) -> None:
        """New-style body with typed source returns 200."""
        store = _build_store()
        client = TestClient(_make_app(store))

        with patch(_PATCH_TARGET, return_value=_ok_response()):
            response = client.put(
                f"/api/v1/nodes/{_WP_ID}/properties",
                json={
                    "properties": {"envsns": {"temp_high": 40.0}},
                    "sourceKind": "operator",
                    "sourceSubsystem": "operator.device_control",
                },
            )

        assert response.status_code == 200

    def test_legacy_string_source_rejected(self) -> None:
        """A free-string source field is refused (422)."""
        store = _build_store()
        client = TestClient(_make_app(store))

        response = client.put(
            f"/api/v1/nodes/{_WP_ID}/properties",
            json={
                "properties": {"envsns": {"temp_high": 40.0}},
                "source": "Control: Sensor",
            },
        )
        # Missing required sourceKind + sourceSubsystem → 422 Unprocessable Entity
        assert response.status_code == 422

    def test_missing_source_kind_rejected(self) -> None:
        """Omitting sourceKind is rejected even if sourceSubsystem is present."""
        store = _build_store()
        client = TestClient(_make_app(store))

        response = client.put(
            f"/api/v1/nodes/{_WP_ID}/properties",
            json={
                "properties": {"envsns": {"temp_high": 40.0}},
                "sourceSubsystem": "operator.device_control",
            },
        )
        assert response.status_code == 422

    def test_set_device_properties_receives_tuple_source(self) -> None:
        """Route must pass a typed (SourceKind, SourceSubsystem) tuple, not a string."""
        from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem

        store = _build_store()
        client = TestClient(_make_app(store))

        with patch(_PATCH_TARGET, return_value=_ok_response()) as mock_fn:
            client.put(
                f"/api/v1/nodes/{_WP_ID}/properties",
                json={
                    "properties": {"envsns": {"temp_high": 40.0}},
                    "sourceKind": "operator",
                    "sourceSubsystem": "operator.device_control",
                },
            )

        _args, kwargs = mock_fn.call_args
        assert kwargs["source"] == (SourceKind.OPERATOR, SourceSubsystem.DEVICE_CONTROL_TAB)


def _queued() -> SetDevicePropertiesResponse:
    return SetDevicePropertiesResponse(
        status="queued",
        applied_properties={NODE_SET: {"commissioned": True}},
        failed_properties={},
    )


class TestPatchCommissioned:
    """PATCH /{id}/commissioned — the in-service toggle."""

    def test_a_node_goes_into_service(self) -> None:
        """The happy path, through the real setter: record, device, audit row."""
        store = _build_store()
        audit_log = MagicMock()
        app = _make_app(store, _registry(_node("controller", {NODE_SET: {}, "pwr": {}})), audit_log)

        with (
            patch(_SETTER_DEVICE_WRITE, return_value=_queued()) as device_write,
            patch("src.api.routers.node_routes_mutations.get_actor", return_value="operator@example.com"),
        ):
            response = TestClient(app).patch(
                f"/api/v1/nodes/{_WP_ID}/commissioned",
                json={"isCommissioned": True},
            )

        assert response.status_code == 200
        body = response.json()["data"]
        assert body["isCommissioned"] is True
        assert body["commissionedBy"] == "operator@example.com"
        assert body["deviceWriteStatus"] == "queued"

        config = store.get(NodeConfig, _WP_ID)
        assert config is not None
        assert config.commissioned_at is not None
        assert config.commissioned_by == "operator@example.com"

        assert device_write.call_count == 1
        assert audit_log.write.call_args.kwargs["action"] == "commission_node"
        assert audit_log.write.call_args.kwargs["user"] == "operator@example.com"

    def test_taking_a_node_out_of_service_records_the_reason(self) -> None:
        """ "Why" is the interesting half of a withdrawal, so it rides the audit row."""
        store = _build_store()
        store.put(
            NodeConfig,
            _WP_ID,
            NodeConfig(
                node_id=_WP_ID,
                device_id=_DEVICE_ID,
                name=_WP_ID,
                commissioned_at=1_700_000_000.0,
                commissioned_by="someone-else",
            ),
            source="test_setup",
        )
        audit_log = MagicMock()
        app = _make_app(store, _registry(_node("controller", {NODE_SET: {}, "pwr": {}})), audit_log)

        with (
            patch(_SETTER_DEVICE_WRITE, return_value=_queued()),
            patch("src.api.routers.node_routes_mutations.get_actor", return_value="operator@example.com"),
        ):
            response = TestClient(app).patch(
                f"/api/v1/nodes/{_WP_ID}/commissioned",
                json={"isCommissioned": False, "reason": "sensor replaced, awaiting recalibration"},
            )

        assert response.status_code == 200
        body = response.json()["data"]
        assert body["isCommissioned"] is False
        # The stamp and its actor clear together — a date left on a withdrawn
        # node is what made it look live to date-filtered queries.
        assert body["commissionedBy"] is None

        config = store.get(NodeConfig, _WP_ID)
        assert config is not None
        assert config.commissioned_at is None
        assert config.commissioned_by is None

        kwargs = audit_log.write.call_args.kwargs
        assert kwargs["action"] == "decommission_node"
        assert kwargs["details"]["reason"] == "sensor replaced, awaiting recalibration"

    def test_an_unpolled_device_is_not_refused(self) -> None:
        """Absence of evidence is not evidence of a kind without a service state.

        A gateway that has just restarted holds no node for any device until
        its first poll lands. Refusing here would block an operator from
        taking a real node out of service exactly when they most want to.
        """
        store = _build_store()
        app = _make_app(store, _registry(None))

        with (
            patch(_SETTER_DEVICE_WRITE, return_value=_queued()),
            patch("src.api.routers.node_routes_mutations.get_actor", return_value="operator@example.com"),
        ):
            response = TestClient(app).patch(
                f"/api/v1/nodes/{_WP_ID}/commissioned",
                json={"isCommissioned": True},
            )

        assert response.status_code == 200

    @pytest.mark.parametrize(
        ("device_type", "feature_sets", "status"),
        [
            ("controller", {NODE_SET: {}, "pwr": {}}, 403),  # declares nothing: may move hardware
            ("env_sensor", {NODE_SET: {}, "envsns": {}}, 200),  # declares it moves none
        ],
    )
    def test_an_agent_may_change_service_only_where_it_moves_no_hardware(
        self, device_type: str, feature_sets: dict[str, Any], status: int
    ) -> None:
        store = _build_store()
        app = _make_app(store, _registry(_node(device_type, feature_sets)))

        with (
            patch(_SETTER_DEVICE_WRITE, return_value=_queued()),
            patch("src.api.routers.node_routes_mutations.is_agent_request", return_value=True),
        ):
            response = TestClient(app).patch(
                f"/api/v1/nodes/{_WP_ID}/commissioned",
                json={"isCommissioned": True, "reason": "checklist complete; put in service by agent"},
            )

        assert response.status_code == status, response.text
        if status == 403:
            assert response.json()["type"] == "urn:problem-type:agent-may-not-change-service"

    def test_an_unknown_node_is_a_404(self) -> None:
        store = Store()
        store.register(NodeConfig)
        app = _make_app(store, _registry(None))

        response = TestClient(app).patch(
            "/api/v1/nodes/wp-nope/commissioned",
            json={"isCommissioned": True},
        )

        assert response.status_code == 404
        assert response.json()["type"] == "urn:problem-type:node-not-found"


class TestTheGenericRouteWillNotCommission:
    """Service changes go through the audited route or not at all.

    ``node.commissioned`` is an ordinary RW_NV property, so the generic
    property-write endpoint would happily carry it — and a device put into
    service that way starts running with no stamp, no actor, and no audit row
    saying who did it. The refusal is what keeps "who commissioned this?"
    answerable, so it is a typed 409 pointing at the route that does record it,
    not a silent drop.
    """

    def _body(self, properties: dict[str, Any]) -> dict[str, object]:
        return {
            "properties": properties,
            "sourceKind": "operator",
            "sourceSubsystem": "operator.site_ops",
        }

    def _put(self, properties: dict[str, Any]) -> Any:
        app = _make_app(_build_store())
        with patch(_PATCH_TARGET, return_value=_ok_response()) as write:
            response = TestClient(app).put(f"/api/v1/nodes/{_WP_ID}/properties", json=self._body(properties))
        return response, write

    def test_commissioning_through_the_generic_route_is_refused(self) -> None:
        response, write = self._put({NODE_SET: {"commissioned": True}})

        assert response.status_code == 409
        problem = response.json()
        assert problem["type"] == "urn:problem-type:commissioned-write-not-audited"
        assert f"/nodes/{_WP_ID}/commissioned" in problem["detail"]
        write.assert_not_called()

    def test_decommissioning_through_it_is_refused_too(self) -> None:
        """Withdrawing service unrecorded is the worse half: a node stops."""
        response, write = self._put({NODE_SET: {"commissioned": False}})

        assert response.status_code == 409
        write.assert_not_called()

    def test_riding_alongside_a_legitimate_write_does_not_smuggle_it_through(self) -> None:
        """The whole batch is refused — a partial apply would be the same defect."""
        response, write = self._put({NODE_SET: {"commissioned": True}, "envsns": {"temp_high": 40.0}})

        assert response.status_code == 409
        write.assert_not_called()

    def test_its_neighbours_in_the_same_feature_set_still_write(self) -> None:
        """The refusal is one property, not the ``node`` feature set."""
        response, write = self._put({NODE_SET: {"lat": 334500000}})

        assert response.status_code == 200
        write.assert_called_once()
