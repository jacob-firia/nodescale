# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Device-notes FastAPI dependencies."""

from typing import TYPE_CHECKING

from fastapi import Request

if TYPE_CHECKING:
    from src.core.devices.ports import DeviceNoteRepoPort


async def get_device_note_repo(request: Request) -> "DeviceNoteRepoPort":
    """Factory for the device-notes repository, resolved from app.state.

    Typed as the port rather than the concrete repository: a router that names
    ``src.infrastructure.persistence`` — even under TYPE_CHECKING — breaks the
    "routers must not bypass core" import contract.
    """
    return request.app.state.device_note_repo
