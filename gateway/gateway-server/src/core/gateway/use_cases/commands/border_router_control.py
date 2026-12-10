# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commands: wsbrd border-router network-refresh operations.

Thin application-layer wrappers over a border-router control adapter (an
infrastructure/mesh-slice concern). The caller constructs the adapter and
passes it in, keeping this module pure.
"""

from __future__ import annotations

from typing import Any


async def increment_pan_version_command(br_control: Any) -> dict[str, Any]:
    """Force a Wi-SUN PAN Version increment via the border-router control adapter."""
    result: dict[str, Any] = await br_control.increment_pan_version()
    return result


async def increment_rpl_dodag_version_command(br_control: Any) -> dict[str, Any]:
    """Force an RPL DODAG version increment (global routing-tree repair)."""
    result: dict[str, Any] = await br_control.increment_rpl_dodag_version()
    return result
