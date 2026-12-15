# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Bulk property write routes for nodes (fleet-wide device config).

POST /api/v1/nodes/bulk/properties writes a property batch to a set of
devices as one tracked bulk job. What may be written is a rule, not a list:
RW_NV only, nothing another command owns, nothing read-only — see
`fleet_write_refusal`. Dispatch goes through CommandService, as every command does, so
the job is a command: its ID is the command ID, and it is watched and
cancelled through the commands routes (`/api/v1/commands/{command_id}`).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, status

from src.api.authz import Role, min_role
from src.api.dependencies.commands_deps import get_command_service
from src.core.devices.rules.validate_properties import validate_and_coerce_properties
from src.core.devices.schemas.bulk_job_schemas import BulkJobResponse, BulkSetPropertiesRequest
from src.core.devices.use_cases.bulk_job_orchestrator import fleet_write_refusal
from src.core.devices.use_cases.commands.command import Command
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
)
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.mesh.compiled_specs import compiled_set_hints

log = logging.getLogger(__name__)


def build_node_bulk_router(response_model: type[BulkJobResponse] = BulkJobResponse) -> APIRouter:
    """The bulk property route, answering with ``response_model``.

    A pack that runs bulk jobs of its own gives a subclass of the core's
    ``BulkJobResponse`` with their fields (the ``bulk_job`` response model
    slot); the composition root builds this router from it, so a product's
    schema names those fields only when one of its packs fills them. A
    property job leaves them at their defaults.
    """
    router = APIRouter(prefix="/bulk", tags=["Nodes - Bulk Operations"])

    @router.post(
        "/properties",
        response_model=ApiResponse[response_model],  # type: ignore[valid-type]
        status_code=status.HTTP_201_CREATED,
        dependencies=[min_role(Role.OPERATOR)],
    )
    async def create_bulk_set_properties_job(
        request: BulkSetPropertiesRequest,
        command_service=Depends(get_command_service),
    ) -> ApiResponse[BulkJobResponse]:
        """Create a bulk set-properties job for multiple nodes.

        Writes the same property batch to every target device as an asynchronous
        bulk job. Only RW_NV properties are accepted, so an offline device queues
        the write and receives it on reconnect — which is why the rule exists:
        anything else would silently cover only the reachable subset. The job ID
        is its command ID: monitor via GET /api/v1/commands/{command_id}, cancel
        via DELETE on the same path.

        Args:
            request: Device IDs plus the property batch to write

        Returns:
            BulkJobResponse with job ID (== command ID) and initial status
        """
        from datetime import UTC, datetime
        from uuid import uuid4

        from src.core.devices.use_cases.commands.command_errors import CommandError
        from src.infrastructure.server.request_context import get_actor, get_auth_source, get_client_ip

        # Fleet-writability gate up front so violations surface as a 400 problem
        # detail naming the property and saying why, not a FAILED command. The
        # orchestrator re-checks at job creation (defense in depth).
        refusals = sorted(
            reason
            for fs_name, props in request.properties.items()
            for prop_name in props
            if (reason := fleet_write_refusal(fs_name, prop_name)) is not None
        )
        if refusals:
            raise ApiError(
                status=400,
                title="Property Not Allowed",
                detail="Properties not allowed for fleet bulk write: " + "; ".join(refusals),
                type_uri="urn:problem-type:bulk-property-not-allowed",
            )

        # Validate values through the same codec coercion path as any HTTP
        # property write, and against the compiled sets' spec ranges as a
        # single node's write is, so a bad value fails the whole request
        # rather than N device tasks.
        validation = validate_and_coerce_properties(request.properties, hints=compiled_set_hints())
        if validation.failed_properties or not validation.valid_properties:
            errors = [
                f"{fs_name}: {msg}" for fs_name, messages in validation.failed_properties.items() for msg in messages
            ]
            raise ApiError(
                status=400,
                title="Invalid Property Value",
                detail="; ".join(errors) or "No valid properties in request",
                type_uri="urn:problem-type:bulk-property-invalid",
            )

        command = Command(
            command_id=uuid4(),
            created_at=datetime.now(tz=UTC),
            finished_at=None,
            kind=CommandKind.FLEET_SET_PROPERTIES,
            # The caller names itself, so a write is filed against the surface that
            # made it. The default is the UI, which is what every existing caller is.
            source_kind=request.source_kind or SourceKind.OPERATOR,
            source_subsystem=request.source_subsystem or SourceSubsystem.FLEET_WIZARD,
            source_actor=get_actor(),
            client_ip=get_client_ip(),
            auth_source=get_auth_source(),
            target_set=tuple(request.device_ids),
            parameters={"properties": validation.valid_properties},
            status=CommandStatus.PENDING,
            cancellation_contract=CancellationContract.SOFT_TICK,
            message=None,
        )

        try:
            handle = command_service.execute_command(command)
        except CommandError:
            raise  # the global error handlers map each CommandError subclass to its HTTP status
        except ValueError as e:
            log.warning("Invalid request for bulk set-properties job: %s", e)
            raise ApiError(
                status=400,
                title="Invalid Request",
                detail=str(e),
                type_uri="urn:problem-type:invalid-request",
            ) from e
        except KeyError as e:
            log.error("Missing configuration for bulk set-properties job: %s", e, exc_info=True)
            raise ApiError(
                status=500,
                title="Configuration Error",
                detail=f"Server configuration missing for: {e}",
                type_uri="urn:problem-type:configuration-error",
            ) from e
        except Exception as e:
            log.error("Unexpected error creating bulk set-properties job: %s", e, exc_info=True)
            raise ApiError(
                status=500,
                title="Internal Server Error",
                detail="An unexpected error occurred. Please contact support.",
                type_uri="urn:problem-type:unexpected-error",
            ) from e

        if handle.initial_status == CommandStatus.FAILED:
            raise ApiError(
                status=500,
                title="Bulk Job Failed",
                detail=f"Handler returned FAILED status for job {handle.command_id}",
                type_uri="urn:problem-type:command-handler-failure",
            )

        log.info(
            "Created bulk set-properties command %s: properties=%s, devices=%d",
            handle.command_id,
            [f"{fs}.{p}" for fs, props in validation.valid_properties.items() for p in props],
            len(request.device_ids),
        )

        return envelope(
            response_model(
                job_id=str(handle.command_id),
                status=handle.initial_status.value,
                message=f"Bulk property job started for {len(request.device_ids)} devices",
                properties=validation.valid_properties,
            )
        )

    return router
