# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Firmware settings and availability API routes."""

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies import get_firmware_provider
from src.core.auth.roles import Role
from src.core.firmware.constants import APP_PROCESSOR
from src.core.firmware.rules.bundle_rules import bundle_filename
from src.core.firmware.rules.image_targets import IMAGE_TARGETS, ImageApply, processor_sequence
from src.core.firmware.rules.library_kinds import LIBRARY_KINDS, library_processors
from src.core.firmware.use_cases.schemas.firmware_responses import (
    AvailableFirmwareResponse,
    FirmwareInfo,
    FirmwareSettings,
    FirmwareSettingsResponse,
    FirmwareTarget,
    FirmwareTargetProperties,
    FirmwareTargetsResponse,
)
from src.core.firmware.use_cases.settings_loader import (
    FirmwareSettingsStorageError,
    load_firmware_settings,
    save_firmware_settings,
)
from src.infrastructure.config import Settings, get_settings
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope

log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/settings", response_model=ApiResponse[FirmwareSettingsResponse], dependencies=[min_role(Role.VIEWER)])
async def get_firmware_settings(
    settings: Settings = Depends(get_settings),
) -> ApiResponse[FirmwareSettingsResponse]:
    """Get the firmware settings in force, and each one's default."""
    fw_settings = load_firmware_settings(Path(settings.FIRMWARE_SETTINGS_PATH))
    return envelope(FirmwareSettingsResponse(settings=fw_settings))


@router.post("/settings", response_model=ApiResponse[FirmwareSettingsResponse], dependencies=[min_role(Role.OPERATOR)])
async def update_firmware_settings(
    body: FirmwareSettings,
    settings: Settings = Depends(get_settings),
) -> ApiResponse[FirmwareSettingsResponse]:
    """Update firmware settings.

    Only the settings the body names change; the others keep the values in
    force, so a client that knows fewer settings than the gateway does not
    reset the rest to their defaults.

    A save that cannot be stored is refused with 507 Insufficient Storage and
    a detail naming the cause (missing folder, no permission, disk full), so
    the operator's page shows why. The settings in force do not change.
    """
    path = Path(settings.FIRMWARE_SETTINGS_PATH)
    in_force = load_firmware_settings(path).model_dump()
    merged = FirmwareSettings.model_validate({**in_force, **body.model_dump(include=body.model_fields_set)})
    try:
        save_firmware_settings(path, merged)
    except FirmwareSettingsStorageError as e:
        log.exception("Firmware settings not saved")
        raise ApiError(
            status=507,
            title="Settings Not Saved",
            detail=f"Firmware rollout settings were not saved: {e}. The settings in force are unchanged.",
            type_uri="urn:problem-type:storage-error",
        ) from e
    log.info("Firmware settings updated: %s", merged.model_dump())
    return envelope(
        FirmwareSettingsResponse(
            settings=merged,
            message="Settings saved successfully",
        )
    )


def _library_filename(processor: str, version: str) -> str:
    """The file name a library entry is stored under, for a provider with no path."""
    if processor == APP_PROCESSOR:
        app, _, bundle_version = version.partition("@")
        return bundle_filename(app, bundle_version)
    if LIBRARY_KINDS.get(processor) is not None:
        return LIBRARY_KINDS.filename(processor, version)
    return f"{processor}-v{version.replace('.', '_')}.gbl"


@router.get("/available", response_model=ApiResponse[AvailableFirmwareResponse], dependencies=[min_role(Role.VIEWER)])
async def get_available_firmware(
    firmware_provider: Any = Depends(get_firmware_provider),
) -> ApiResponse[AvailableFirmwareResponse]:
    """Get list of available firmware files.

    Returns all firmware files found in the TFTP directory, parsed by
    processor type and version: the image targets' .gbl images and the
    application bundles (processor app, version "<app>@<version>").
    """
    firmware_list = []

    for processor in library_processors():
        versions = firmware_provider.get_available_versions(processor)
        for version in versions:
            path = firmware_provider.get_firmware_path(processor, version)
            filename = path.name if path else _library_filename(processor, version)
            size_bytes = firmware_provider.get_firmware_size(processor, version)
            # mtime reflects the atomic temp→rename write performed by the
            # upload command, so it accurately answers the operator's
            # "did it really take, and when?" question.
            uploaded_at = firmware_provider.get_firmware_mtime(processor, version)

            firmware_list.append(
                FirmwareInfo(
                    processor=processor,
                    version=version,
                    filename=filename,
                    size_bytes=size_bytes,
                    checksum=None,
                    uploaded_at=uploaded_at,
                )
            )

    return envelope(AvailableFirmwareResponse(firmware=firmware_list))


@router.get("/targets", response_model=ApiResponse[FirmwareTargetsResponse], dependencies=[min_role(Role.VIEWER)])
async def get_firmware_targets() -> ApiResponse[FirmwareTargetsResponse]:
    """What this product's nodes take firmware for, and how each applies.

    The image targets come from the product's packs (``PackRegistration.image_targets``),
    in their order; the application bundles follow. ``applyOrder`` is the order a
    rollout or a multicast update applies them in. A console lists, labels and orders
    the kinds from this answer and reads each node's versions by these ids.
    """
    order = {name: i for i, name in enumerate(processor_sequence())}
    multicast = {t.id for t in IMAGE_TARGETS.all() if t.multicast_target is not None}
    targets = [
        FirmwareTarget(
            id=t.id,
            label=t.label,
            description=t.description,
            kind="image",
            apply="self" if t.apply is ImageApply.SELF else "fed",
            apply_order=order[t.id],
            multicast=t.id in multicast,
            properties=FirmwareTargetProperties(
                goal=t.properties.goal,
                current=t.properties.current,
                progress=t.properties.progress,
                state=t.properties.state,
                error=t.properties.error,
                armed=t.properties.armed,
                commit=t.properties.commit,
            ),
        )
        for t in IMAGE_TARGETS.all()
    ]
    targets.append(
        FirmwareTarget(
            id=APP_PROCESSOR,
            label="App",
            description="The program the node runs on its core.",
            kind="bundle",
            apply="bundle",
            apply_order=order[APP_PROCESSOR],
            multicast=True,
        )
    )
    return envelope(FirmwareTargetsResponse(targets=targets))
