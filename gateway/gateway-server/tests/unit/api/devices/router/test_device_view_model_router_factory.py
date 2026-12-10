# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the product-composed device view-model router factory.

`build_device_view_model_router` assembles the
`/api/v1/devices` view-model surface over a product-supplied set of variant
types, always appending the generic ("unknown") variant terminal. These tests
prove the generic-only shape — a product whose packs contribute no variants —
builds, serves, and serialises a generic-only surface, without booting the whole
app or touching the committed OpenAPI snapshots.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import (
    get_gateway_settings_service,
    get_node_registry,
    get_view_model_cache,
)
from src.api.routers.device_view_model_routes import (
    build_device_view_model_router,
    validate_view_model_variants,
)
from src.core.devices.enums import NodeStatusEnum
from src.core.devices.rules.node_view_model_base import FirmwareStatus
from src.core.devices.rules.node_view_model_types import GenericNodeViewModel
from src.core.devices.rules.primary_state_types import PrimaryStateTone
from src.infrastructure.store import get_store
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


def _generic_vm(device_id: str = "WP-DEMO-1") -> GenericNodeViewModel:
    """A minimal, fully-populated generic ("unknown") view model."""
    return GenericNodeViewModel(
        id=device_id,
        name="Demo Node",
        mac_address="00:11:22:33:44:55",
        is_online=True,
        quality="good",
        primary_state_label="Online",
        primary_state_tone=PrimaryStateTone.NEUTRAL,
        node_status=NodeStatusEnum.ONLINE,
        firmware=FirmwareStatus(),
    )


class _FakeCache:
    """Cache-on stand-in serving a single generic view model."""

    def __init__(self, vm: GenericNodeViewModel) -> None:
        self._vm = vm

    def all_node_vms(self) -> list[GenericNodeViewModel]:
        return [self._vm]

    def get_node_vm(self, device_id: str) -> GenericNodeViewModel | None:
        return self._vm if device_id == self._vm.id else None

    def encoded_page(self, offset: int, limit: int) -> tuple[list[bytes], int]:
        """The list route's read: each VM's JSON as the real cache encodes it, and the total."""
        page = [self._vm][offset : offset + limit]
        return [vm.__pydantic_serializer__.to_json(vm) for vm in page], 1


class _FakeSettings:
    def get_view_model_cache_enabled(self) -> bool:
        return True


def _demo_client(vm: GenericNodeViewModel) -> TestClient:
    """Mount the generic-only (empty pack variants) router on a bare app.

    The cache-on branch short-circuits before touching the node registry / store,
    but FastAPI resolves every declared dependency before invoking the endpoint,
    so all four are overridden.
    """
    app = sign_in(FastAPI())
    app.include_router(
        build_device_view_model_router([]),
        prefix="/api/v1/devices",
        tags=["Devices"],
    )
    app.dependency_overrides[get_view_model_cache] = lambda: _FakeCache(vm)
    app.dependency_overrides[get_gateway_settings_service] = lambda: _FakeSettings()
    app.dependency_overrides[get_node_registry] = lambda: object()
    app.dependency_overrides[get_store] = lambda: object()
    return TestClient(app)


def test_generic_only_single_endpoint_serves_and_serialises() -> None:
    vm = _generic_vm("WP-DEMO-1")
    client = _demo_client(vm)

    resp = client.get("/api/v1/devices/WP-DEMO-1/view-model")

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["kind"] == "unknown"
    assert data["id"] == "WP-DEMO-1"
    assert data["macAddress"] == "00:11:22:33:44:55"


def test_generic_only_list_endpoint_serves_and_serialises() -> None:
    vm = _generic_vm("WP-DEMO-1")
    client = _demo_client(vm)

    resp = client.get("/api/v1/devices/view-models")

    assert resp.status_code == 200
    items = resp.json()["data"]["items"]
    assert len(items) == 1
    assert items[0]["kind"] == "unknown"


def test_generic_only_openapi_has_no_pack_variants() -> None:
    """With no pack variants the union carries only the generic variant.

    The response model collapses to the bare generic model (a single-member
    "union" is not a discriminated union), so the served spec references
    `GenericNodeViewModel` and no other variant schema.
    """
    app = sign_in(FastAPI())
    app.include_router(build_device_view_model_router([]), prefix="/api/v1/devices")
    schemas = app.openapi()["components"]["schemas"]

    variants = [name for name in schemas if name.endswith("NodeViewModel")]
    assert variants == ["GenericNodeViewModel"], f"pack variants leaked into the generic-only surface: {variants}"


def test_validate_view_model_variants_rejects_unregistered_kind() -> None:
    """A variant whose `kind` is not a registered device kind is caught at composition."""
    from src.core.devices.rules.node_view_model_base import NodeViewModelBase

    class _BogusNodeViewModel(NodeViewModelBase):
        kind: str = "definitely-not-a-device-kind"

    with pytest.raises(RuntimeError, match="not a registered device kind"):
        validate_view_model_variants([_BogusNodeViewModel])
