# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Command: reset a radio's co-processor."""

from __future__ import annotations

from typing import Any


async def reset_rcp_command(rcp_manager: Any) -> dict[str, Any]:
    """Reset RCP configuration and return raw result dict.

    Caller is responsible for constructing the RCP manager (an
    infrastructure adapter) — keeps this module pure application code.
    """
    result: dict[str, Any] = await rcp_manager.reset_rcp()
    return result
