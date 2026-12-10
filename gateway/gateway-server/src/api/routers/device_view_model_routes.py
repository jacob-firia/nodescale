# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Canonical per-device view-model GET endpoints.

A device's view model is one variant of a discriminated union over `kind`: one
variant per device kind the product's packs define, plus the generic (`unknown`)
fallback.

**Product-composed union.** The response-model union is assembled at composition
time by `build_device_view_model_router(variants)`. A product's composition root
(`src.app.create_app`) passes the pack-contributed variant types; the generic
variant is always included and terminal, so a product whose packs contribute no
variants serves a generic-only surface. This is the one place where "per-pack
routers" and "schema composition" intersect.

The `device_id` path param is the node id (a node is the device).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any, Union

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import Field

from src.api.authz.require import min_role
from src.api.dependencies import (
    get_gateway_settings_service,
    get_node_registry,
    get_view_model_cache,
)
from src.core.auth.roles import Role
from src.core.devices.node_queries import get_config
from src.core.devices.rules.device_classification import device_kind_discriminators

# Runtime import (NOT type-checking): FastAPI resolves this router's return annotations
# via get_type_hints at startup, so NodeViewModelBase must be in the runtime namespace.
from src.core.devices.rules.node_view_model_base import NodeViewModelBase  # noqa: TC001
from src.core.devices.rules.node_view_model_types import GenericNodeViewModel
from src.core.devices.use_cases.queries.get_device_view_models import (
    get_device_view_model as build_device_view_model,
)
from src.core.devices.use_cases.queries.get_device_view_models import (
    get_device_view_models,
)
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, PaginatedList, envelope, paginated_envelope_json
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic import BaseModel

    from src.core.devices.node_domain import NodeRegistry


def validate_view_model_variants(
    variants: Sequence[type[NodeViewModelBase]],
) -> Sequence[type[NodeViewModelBase]]:
    """Assert each composed variant's ``kind`` is a registered device kind.

    Runs the ROLES-backed device-kind drift-check over the *composed* variant set
    (whatever packs a product contributed, deduped in registration order), so a
    variant whose ``kind`` is not a known device kind is caught at composition —
    not at serialize time — proving the VM-union factory and the device-kind
    registry have not drifted. Returns the variants unchanged for call-site
    chaining.
    """
    known = device_kind_discriminators()
    for variant in variants:
        kind = variant.model_fields["kind"].default
        if kind not in known:
            raise RuntimeError(
                f"{variant.__name__}.kind={kind!r} is not a registered device kind "
                f"(known: {sorted(known)}); the VM-union factory and the "
                "device-kind registry have drifted."
            )
    return variants


def view_model_kinds(variants: Sequence[type[BaseModel]]) -> frozenset[str]:
    """The ``kind`` discriminators a composed set of variants serves."""
    return frozenset(variant.model_fields["kind"].default for variant in variants)


def build_device_view_model_router(variants: Sequence[type[BaseModel]]) -> APIRouter:
    """Build the canonical per-device view-model router over a composed union.

    ``variants`` are the product's pack-contributed NodeViewModel variant
    types, one per device kind its packs define. The generic (``unknown``) variant
    is ALWAYS included and terminal, so a product whose packs define none passes an
    empty ``variants`` and serves a generic-only surface.

    The response-model item type is
    ``Annotated[Union[*variants, Generic], Field(discriminator="kind")]`` when any
    pack variant is present, or the bare generic model when it is not — a
    single-member "union" is not a discriminated union, so the discriminator
    wrapper is dropped in that case.
    """
    all_variants: tuple[type[BaseModel], ...] = (*variants, GenericNodeViewModel)
    # A node of a kind this union does not carry is served as the generic variant.
    served_kinds = view_model_kinds(all_variants)
    response_item: Any
    if len(all_variants) == 1:
        response_item = GenericNodeViewModel
    else:
        response_item = Annotated[Union[all_variants], Field(discriminator="kind")]

    router = APIRouter()

    @router.get(
        "/view-models",
        # The cache-on path returns the body as bytes, which FastAPI passes
        # through without validating; the model still describes it, for the
        # OpenAPI schema and for the cache-off path, which FastAPI serializes as
        # usual.
        response_model=ApiResponse[PaginatedList[response_item]],
        summary="List device view models (paginated)",
        dependencies=[min_role(Role.VIEWER)],
    )
    async def list_device_view_models(
        request: Request,
        cache: Any = Depends(get_view_model_cache),
        settings_service: Any = Depends(get_gateway_settings_service),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=50, ge=1, le=200, alias="pageSize"),
        node_registry: NodeRegistry = Depends(get_node_registry),
        store: Any = Depends(get_store),
    ) -> Response | ApiResponse[PaginatedList[NodeViewModelBase]]:
        """Paginated list of the canonical per-device view model, one per discovered node."""
        offset = (page - 1) * page_size
        if cache is not None and settings_service.get_view_model_cache_enabled():
            # Every open tab polls this list, and encoding up to 200 view models
            # was most of what a page cost. The cache keeps each stored view
            # model's JSON until a rebuild replaces it, so a page is a join of
            # those bytes: only the devices rebuilt since the last read are
            # encoded again.
            items, total = cache.encoded_page(offset, page_size)
            return Response(
                content=paginated_envelope_json(items, total_count=total, page=page, page_size=page_size),
                media_type="application/json",
            )
        # Cache-off fallback: the one context-rich construction path, so the
        # inline build mirrors the cache-on recompute (same ids, same context-resolved
        # headlines) rather than a context-less, MAC-keyed loop.
        vms = get_device_view_models(
            node_registry=node_registry,
            store=store,
            gateway_context_service=getattr(request.app.state, "gateway_context_service", None),
            alarm_registry=getattr(request.app.state, "alarm_registry", None),
            served_kinds=served_kinds,
            setup_incomplete_fn=getattr(request.app.state, "setup_incomplete", None),
        )
        total = len(vms)
        return envelope(
            PaginatedList.from_page(
                items=vms[offset : offset + page_size],
                total_count=total,
                page=page,
                page_size=page_size,
            )
        )

    @router.get(
        "/{device_id}/view-model",
        response_model=ApiResponse[response_item],
        summary="Get the discriminated-union view model for a single device",
        dependencies=[min_role(Role.VIEWER)],
    )
    async def get_device_view_model(
        device_id: str,
        request: Request,
        cache: Any = Depends(get_view_model_cache),
        settings_service: Any = Depends(get_gateway_settings_service),
        store: Any = Depends(get_store),
        node_registry: NodeRegistry = Depends(get_node_registry),
    ) -> ApiResponse[NodeViewModelBase]:
        """Returns a NodeViewModel variant for the given device (node).

        The `kind` discriminator selects the concrete variant: a device kind
        a pack defines, or `unknown`.
        """
        if cache is not None and settings_service.get_view_model_cache_enabled():
            vm = cache.get_node_vm(device_id)
            if vm is None:
                raise ApiError(
                    status=404,
                    title="Not Found",
                    detail=f"Device '{device_id}' not in cache",
                    type_uri="urn:problem-type:node-not-found",
                )
            return envelope(vm)
        config = get_config(store, device_id)
        if not config:
            raise ApiError(
                status=404,
                title="Not Found",
                detail=f"Device '{device_id}' not found",
                type_uri="urn:problem-type:node-not-found",
            )
        node = node_registry.get(config.device_id)
        if node is None:
            from src.core.devices.node_domain import Node

            node = Node(config.device_id)
        # Cache-off fallback: the one context-rich construction path, so the inline
        # build resolves the same context-aware headline the cache-on path serves.
        vm = build_device_view_model(
            device_id,
            node=node,
            gateway_context_service=getattr(request.app.state, "gateway_context_service", None),
            node_id=device_id,
            name=config.name,
            alarm_registry=getattr(request.app.state, "alarm_registry", None),
            served_kinds=served_kinds,
            setup_incomplete_fn=getattr(request.app.state, "setup_incomplete", None),
            is_detached=config.is_detached,
        )
        return envelope(vm)

    return router


# Module-level placeholder kept ONLY so ``routers/__init__`` (which imports this as
# ``_device_vm_router`` into the ``/api/v1/devices`` composite) keeps resolving. The
# VM routes are now product-composed by ``build_device_view_model_router`` at the
# composition root (``src.app.create_app``), not statically mounted here, so this
# router intentionally carries no routes — the ``routers/__init__`` include is a
# no-op.
router = APIRouter()
