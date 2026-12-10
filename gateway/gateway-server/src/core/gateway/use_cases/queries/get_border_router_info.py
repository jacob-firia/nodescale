# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Query: which meshes this gateway runs, each one's border router, and what it can do."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.gateway.use_cases.schemas.gateway_schemas import BorderRouterCapabilities, BorderRouterInfo

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.mesh.border_router.radios import Mesh


def get_border_router_info(meshes: Iterable[Mesh]) -> list[BorderRouterInfo]:
    """Describe each running mesh's border-router adapter for the web, in radio order."""
    infos = []
    for mesh in meshes:
        caps = mesh.adapter.capabilities
        infos.append(
            BorderRouterInfo(
                mesh=mesh.id,
                kind=mesh.adapter.kind,
                capabilities=BorderRouterCapabilities(
                    technology=caps.technology,
                    passive_full_topology=caps.passive_full_topology,
                    has_parent_hierarchy=caps.has_parent_hierarchy,
                    mesh_wide_link_metrics=caps.mesh_wide_link_metrics,
                    refresh_operations=list(caps.refresh_operations),
                    max_routing_nodes=caps.max_routing_nodes,
                ),
            )
        )
    return infos
