# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The facts API: what the gateway knows about its site, read in one place.

The console, a custom dashboard and an agent all read the site here rather
than each assembling it from per-node routes, so they agree on every value.
Each route is built from the queries that already serve its parts. Every
route is a read a viewer may make.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, Request

from src.api.authz import Role, min_role
from src.api.dependencies import get_commands_manager, get_mesh_service, get_node_registry
from src.api.dependencies.alarm_registry_deps import get_alarm_registry
from src.api.schemas.facts import PackGuide, PackTopicResponse, PackTopicSummary
from src.core.devices.schemas.site_snapshot import SiteSnapshotResponse
from src.core.devices.use_cases.queries.get_site_snapshot import get_site_snapshot
from src.infrastructure.config import get_settings
from src.infrastructure.errors import ApiError
from src.infrastructure.packs.agent_content import pack_topic, pack_topics, packs_roots
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.infrastructure.store.store import Store
    from src.mesh.service import MeshService

router = APIRouter(prefix="/api/v1/facts", tags=["Facts"])


@router.get("/snapshot", response_model=ApiResponse[SiteSnapshotResponse], dependencies=[min_role(Role.VIEWER)])
async def get_snapshot(
    request: Request,
    store: Store = Depends(get_store),
    node_registry: Any = Depends(get_node_registry),
    commands_manager: Any = Depends(get_commands_manager),
    alarm_registry: AlarmRegistry = Depends(get_alarm_registry),
    mesh_service: MeshService = Depends(get_mesh_service),
) -> ApiResponse[SiteSnapshotResponse]:
    """Every commissioned node's values, active alarms and commissioning checklist, read at one time.

    A node's values are what its `/advanced/values` serves and its checklist what
    `/commissioning/{nodeId}/checklist` serves; this reads them together.
    """
    return envelope(
        get_site_snapshot(
            store,
            node_registry,
            commands_manager,
            alarm_registry,
            poll_interval_sec=mesh_service.poll_interval_sec(),
            learned_service=getattr(request.app.state, "learned_schema_service", None),
        )
    )


def _installed(request: Request) -> list[str]:
    return [pack.id for pack in getattr(request.app.state, "product_packs", ())]


def _not_found(detail: str) -> ApiError:
    return ApiError(status=404, title="Not Found", detail=detail, type_uri="urn:problem-type:not-found")


@router.get("/packs", response_model=ApiResponse[list[PackGuide]], dependencies=[min_role(Role.VIEWER)])
async def get_pack_guides(request: Request) -> ApiResponse[list[PackGuide]]:
    """Each installed pack and the topics it ships for agents: name, one-line summary and kind."""
    roots = packs_roots(get_settings().PACKS_ROOT)
    guides = []
    for pack_id in _installed(request):
        topics = pack_topics(pack_id, roots) or []
        guides.append(
            PackGuide(
                id=pack_id,
                topics=[PackTopicSummary(name=t.name, summary=t.summary, kind=t.kind) for t in topics],
            )
        )
    return envelope(guides)


@router.get(
    "/packs/{pack_id}/topics/{name}",
    response_model=ApiResponse[PackTopicResponse],
    dependencies=[min_role(Role.VIEWER)],
)
async def get_pack_topic(pack_id: str, name: str, request: Request) -> ApiResponse[PackTopicResponse]:
    """One topic of an installed pack, in full. An unknown pack or topic is a 404."""
    if pack_id not in _installed(request):
        raise _not_found(f"No installed pack {pack_id!r}")
    topic = pack_topic(pack_id, name, packs_roots(get_settings().PACKS_ROOT))
    if topic is None:
        raise _not_found(f"Pack {pack_id!r} has no topic {name!r}")
    return envelope(
        PackTopicResponse(pack_id=pack_id, name=topic.name, summary=topic.summary, kind=topic.kind, body=topic.body)
    )
