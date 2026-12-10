# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-device operator notes.

Mounted under the existing ``nodes_router`` (prefix /api/v1/nodes).

Without them, findings about a device end up in its *name* or somewhere the
person standing next to it cannot read. These three routes give them a home on
the device they are about.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies.device_note_deps import get_device_note_repo
from src.api.dependencies.node_deps import get_audit_log_repo
from src.core.auth.roles import Role
from src.core.devices.node_queries import get_config
from src.core.devices.schemas.device_note_schemas import (
    NOTE_VISIBLE_CAP,
    DeviceNote,
    DeviceNoteCreateRequest,
    DeviceNoteDeleteResponse,
    DeviceNotesResponse,
)
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.server.request_context import get_actor
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from src.core.devices.device_note import DeviceNote as StoredNote
    from src.core.devices.ports import AuditLogRepoPort, DeviceNoteRepoPort

log = logging.getLogger(__name__)

router = APIRouter()


def _require_node(store: Any, node_id: str) -> None:
    """404 for a device that does not exist, rather than an empty note list.

    An empty list would read as "this device has no notes", which is a
    different and much more misleading answer than "there is no such device".
    """
    if get_config(store, node_id) is None:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node '{node_id}' not found",
            type_uri="urn:problem-type:node-not-found",
        )


def _resolve_author() -> str | None:
    """Who the server thinks is writing, or None.

    ``get_actor()`` is set by AuthMiddleware and defaults to "unknown" when
    nobody authenticated. Storing that literal would put the word "unknown" in
    a byline as if it were a username; None is the honest value and the card
    renders it as "system".
    """
    actor = get_actor()
    return None if actor in ("unknown", "") else actor


def _to_schema(note: StoredNote) -> DeviceNote:
    return DeviceNote(id=note.id, body=note.body, author=note.author, created_at=note.created_at)


@router.get(
    "/{node_id}/notes", response_model=ApiResponse[DeviceNotesResponse], dependencies=[min_role(Role.VIEWER)]
)
async def list_device_notes(
    node_id: str,
    repo: DeviceNoteRepoPort = Depends(get_device_note_repo),
    store: Any = Depends(get_store),
) -> ApiResponse[DeviceNotesResponse]:
    """This device's notes, newest first, capped at the visible cap."""
    _require_node(store, node_id)
    notes = repo.list_for_node(node_id, limit=NOTE_VISIBLE_CAP)
    return envelope(DeviceNotesResponse(notes=[_to_schema(n) for n in notes], visible_cap=NOTE_VISIBLE_CAP))


@router.post(
    "/{node_id}/notes",
    response_model=ApiResponse[DeviceNote],
    status_code=201,
    dependencies=[min_role(Role.OPERATOR)],
)
async def create_device_note(
    node_id: str,
    body: DeviceNoteCreateRequest,
    repo: DeviceNoteRepoPort = Depends(get_device_note_repo),
    store: Any = Depends(get_store),
) -> ApiResponse[DeviceNote]:
    """Leave a note on this device.

    The author comes from the request context, never the request body — a note
    whose author the reader cannot trust is a rumour.
    """
    _require_node(store, node_id)
    note = repo.add(node_id, body=body.body.strip(), author=_resolve_author())
    log.info("Note added to %s by %s", node_id, note.author or "system")
    return envelope(_to_schema(note))


@router.delete(
    "/{node_id}/notes/{note_id}",
    response_model=ApiResponse[DeviceNoteDeleteResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def delete_device_note(
    node_id: str,
    note_id: int,
    repo: DeviceNoteRepoPort = Depends(get_device_note_repo),
    audit_log_repo: AuditLogRepoPort = Depends(get_audit_log_repo),
    store: Any = Depends(get_store),
) -> ApiResponse[DeviceNoteDeleteResponse]:
    """Remove a note.

    Deleting is a supported operator action: a wrong note is worse than no note.
    The delete is hard, so the audit row written here — body text included — is
    the only remaining record of what was removed. It is written *before* the
    row goes, so a failure to audit cannot leave a silently deleted note.
    """
    _require_node(store, node_id)

    note = repo.get(note_id)
    if note is None or note.node_id != node_id:
        # The node mismatch is a 404 rather than a 403 on purpose: from the
        # caller's position the note genuinely does not exist on this device,
        # and saying "wrong device" would confirm the id exists elsewhere.
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Note {note_id} not found on node '{node_id}'",
            type_uri="urn:problem-type:device-note-not-found",
        )

    audit_log_repo.write(
        action="delete_device_note",
        target=node_id,
        user=get_actor(),
        details={
            "note_id": note.id,
            "body": note.body,
            "author": note.author,
            "created_at": note.created_at.isoformat(),
        },
    )
    repo.delete(note_id)
    return envelope(DeviceNoteDeleteResponse(status="deleted", deleted=_to_schema(note)))
