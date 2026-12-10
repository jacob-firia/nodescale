# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration test: non-writable TFTP root marks firmware degraded at startup."""

import os
from types import SimpleNamespace

import pytest

from src.app import _init_firmware
from src.infrastructure.errors.error_store import ErrorStore
from src.infrastructure.tasks.service_registry import ServiceRegistry

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root bypasses directory write permissions, so the preflight always succeeds",
)
async def test_non_writable_tftp_root_marks_firmware_degraded(tmp_path) -> None:
    ro = tmp_path / "tftp"
    ro.mkdir()
    ro.chmod(0o500)  # owner r-x, no write
    try:
        settings = SimpleNamespace(
            DEV_USE_MOCK_FIRMWARE=False,
            FIRMWARE_TFTP_ROOT=str(ro),
        )
        services = ServiceRegistry()
        error_store = ErrorStore(capacity=16)

        result = await _init_firmware(
            db=None,
            store=None,
            mesh_service=None,
            settings=settings,
            services=services,
            error_store=error_store,
        )

        # Degraded-on-failure: early-return tuple, firmware marked failed.
        # Five Nones — must match the caller's 5-tuple unpack in lifespan
        # (a 4-None return crash-looped the boot instead of degrading).
        assert result == (None, None, None, None, None)
        assert "firmware" in services.failed

        # Error surfaced for GET /api/v1/diag/errors.
        recent = error_store.get_recent(component="firmware.tftp")
        assert any(e["error_code"] == "tftp_root_not_writable" for e in recent)
    finally:
        ro.chmod(0o700)  # restore so pytest can clean up tmp_path


async def test_writable_tftp_root_does_not_mark_degraded_on_preflight(tmp_path) -> None:
    """A writable root passes the preflight; firmware is not degraded *by the probe*.

    (build_firmware runs afterward with None deps and may raise — that is the
    existing degraded-on-failure path, NOT the preflight. We assert the probe
    itself did not record a tftp error and emitted no preflight failure.)
    """
    settings = SimpleNamespace(
        DEV_USE_MOCK_FIRMWARE=False,
        FIRMWARE_TFTP_ROOT=str(tmp_path / "tftp"),
    )
    services = ServiceRegistry()
    error_store = ErrorStore(capacity=16)

    await _init_firmware(
        db=None,
        store=None,
        mesh_service=None,
        settings=settings,
        services=services,
        error_store=error_store,
    )

    # The preflight itself recorded no tftp error.
    tftp_errors = error_store.get_recent(component="firmware.tftp")
    assert tftp_errors == []
    # The probe created the directory.
    assert (tmp_path / "tftp").is_dir()
