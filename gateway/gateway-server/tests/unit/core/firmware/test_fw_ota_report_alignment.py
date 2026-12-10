# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alignment guard: FwOtaState/FwOtaError/AppState/AppError mirror features_desc's wire enums.

The gateway-side IntEnums in src/core/firmware/constants are hand-written
copies of fw_ota_state_t / fw_ota_err_t / app_state_t / app_err_t from shared/features_desc.py
(the single source of truth). This test fails loudly if either side drifts.
"""

from __future__ import annotations

import pytest

from src.core.firmware.constants import AppError, AppState, FwOtaError, FwOtaState
from src.core.firmware.error_codes import APP_ERROR_TO_CODE
from src.mesh import features_desc

pytestmark = pytest.mark.unit


def _wire_values(enum_def) -> dict[str, int]:
    return {v.name: v.value for v in enum_def.values}


def test_fw_ota_state_matches_features_desc() -> None:
    wire = _wire_values(features_desc.FW_OTA_STATE_ENUM)
    ours = {f"FW_OTA_{m.name}": m.value for m in FwOtaState}
    assert ours == wire


def test_fw_ota_error_matches_features_desc() -> None:
    wire = _wire_values(features_desc.FW_OTA_ERR_ENUM)
    expected_names = {
        FwOtaError.NONE: "FW_OTA_ERR_NONE",
        FwOtaError.ERASE_FAILED: "FW_OTA_ERR_ERASE",
        FwOtaError.WRITE_FAILED: "FW_OTA_ERR_WRITE",
        FwOtaError.VERIFY_FAILED: "FW_OTA_ERR_VERIFY",
        FwOtaError.TFTP_ERROR: "FW_OTA_ERR_TFTP",
        FwOtaError.STALL_RETRIES_EXHAUSTED: "FW_OTA_ERR_STALL",
        FwOtaError.COPROC_RPC_FAILED: "FW_OTA_ERR_COPROC_RPC",
        FwOtaError.SLOT_BUSY: "FW_OTA_ERR_SLOT_BUSY",
        FwOtaError.REVERTED: "FW_OTA_ERR_REVERTED",
        FwOtaError.REVERT_PENDING: "FW_OTA_ERR_REVERT_PENDING",
        FwOtaError.SIGNATURE_REFUSED: "FW_OTA_ERR_SIGNATURE",
    }
    assert len(expected_names) == len(FwOtaError)
    ours = {expected_names[m]: m.value for m in FwOtaError}
    assert ours == wire


def test_app_state_matches_features_desc() -> None:
    wire = _wire_values(features_desc.APP_STATE_ENUM)
    ours = {f"APP_STA_{m.name}": m.value for m in AppState}
    assert ours == wire


def test_app_error_matches_features_desc() -> None:
    wire = _wire_values(features_desc.APP_ERR_ENUM)
    ours = {f"APP_ERR_{m.name}": m.value for m in AppError}
    assert ours == wire


def test_every_app_error_but_none_has_a_code() -> None:
    assert set(APP_ERROR_TO_CODE) == set(AppError) - {AppError.NONE}


def test_reported_props_exist_in_registry() -> None:
    """The sta/arm/err key offsets used by FirmwareProperties resolve."""
    from src.core.firmware.rules.firmware_properties import get_firmware_properties

    main = get_firmware_properties("main")
    coproc = get_firmware_properties("coproc")
    assert main.state == "fwMainSta"
    assert main.armed == "fwMainArm"
    assert main.error == "fwMainErr"
    assert coproc.state == "fwCoprocSta"
    assert coproc.error == "fwCoprocErr"
    assert coproc.armed is None
