# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Query: a mesh's join string, and the console commands a node joins with it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.gateway.use_cases.schemas.gateway_schemas import MeshJoinString

if TYPE_CHECKING:
    from src.mesh.border_router.radios import Mesh


async def get_join_string(mesh: Mesh) -> MeshJoinString | None:
    """The join string read from the mesh's border router now, or ``None`` when its stack has none.

    The commands are the ones a node core's console takes: select the
    Thread stack, join with the string, and reboot into the mesh. Nothing here
    keeps the string.
    """
    dataset = await mesh.adapter.join_dataset()
    if dataset is None:
        return None
    return MeshJoinString(
        mesh=mesh.id,
        join_string=dataset,
        commands=["net use thread", f"thread join {dataset}", "sys reboot"],
    )
