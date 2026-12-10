# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Firmware error code definitions."""

from enum import Enum

from src.core.firmware.constants import AppError, FwOtaError


class FirmwareErrorCode(Enum):
    """Machine-readable error codes for firmware update failures."""

    TIMEOUT_TRIGGER = "timeout_trigger"
    TIMEOUT_STALL = "timeout_stall"
    DEVICE_OFFLINE = "device_offline"
    SYNC_ERROR = "sync_error"
    BATCH_CREATE_FAILED = "batch_create_failed"
    TRIGGER_FAILED = "trigger_failed"
    CASCADE_FAILURE = "cascade_failure"
    CANCELLED = "cancelled"
    DEVICE_REJECTED = "device_rejected"
    ROLLBACK_DETECTED = "rollback_detected"
    BOOTLOADER_WEDGE = "bootloader_wedge"
    COMMIT_REJOIN_TIMEOUT = "commit_rejoin_timeout"
    DEVICE_UNREACHABLE = "device_unreachable"
    # Application bundles (processor "app").
    APP_UNSUPPORTED = "app_unsupported"  # the node has no app feature set (older firmware)
    BUNDLE_NOT_FOUND = "bundle_not_found"  # the node could not fetch the bundle from the gateway
    BUNDLE_REJECTED = "bundle_rejected"  # not a bundle, built for another core, or unpackable
    APP_TRIAL_FAILED = "app_trial_failed"  # it installed, and failed its trial; the node rolled back
    # A node's self-recovery (the self-applied target): the new core never confirmed (coprocessor link and
    # registration), so the node put its previous core back, or is fetching it.
    NODE_REVERTED = "node_reverted"
    AWAITING_PREVIOUS = "awaiting_previous"
    # The node refused a signature: an image not signed by the key it was built
    # to trust, or (a secure node) a bundle its site key did not sign.
    SIGNATURE_REFUSED = "signature_refused"
    APP_CRASH_LOOP = "app_crash_loop"  # it passed its trial, then failed 5 times in a row: the safe hold runs
    UNKNOWN = "unknown"


# Failures caused by the device being unreachable rather than by anything wrong
# with the update. They share one recovery rule: do NOT burn a retry while the
# device is away, and requeue from the OFFLINE→ONLINE observer when it returns.
# Read by the orchestrator's retry guard and by the coordinator's recovery hook.
CONNECTIVITY_CAUSED_CODES: frozenset[str] = frozenset(
    {
        FirmwareErrorCode.DEVICE_OFFLINE.value,
        FirmwareErrorCode.COMMIT_REJOIN_TIMEOUT.value,
        FirmwareErrorCode.DEVICE_UNREACHABLE.value,
    }
)


# Boundary mapping from the firmware-reported OTA failure reason (fw*err,
# fw_ota_err_t) onto the FE-facing FirmwareErrorCode vocabulary. The raw
# firmware reason is preserved in the human-readable error_message.
FW_OTA_ERROR_TO_CODE: dict[FwOtaError, FirmwareErrorCode] = {
    FwOtaError.ERASE_FAILED: FirmwareErrorCode.SYNC_ERROR,
    FwOtaError.WRITE_FAILED: FirmwareErrorCode.SYNC_ERROR,
    FwOtaError.VERIFY_FAILED: FirmwareErrorCode.DEVICE_REJECTED,
    FwOtaError.TFTP_ERROR: FirmwareErrorCode.TIMEOUT_STALL,
    FwOtaError.STALL_RETRIES_EXHAUSTED: FirmwareErrorCode.TIMEOUT_STALL,
    FwOtaError.COPROC_RPC_FAILED: FirmwareErrorCode.BOOTLOADER_WEDGE,
    # The multicast receiver could not take the storage slot (a local USB DFU
    # or a mesh verify holds it). Transient: the next pass tries again.
    FwOtaError.SLOT_BUSY: FirmwareErrorCode.SYNC_ERROR,
    # The node rejected the new core and reinstalled the previous one: sending
    # it again would fail the same way (rules/self_recovery.py).
    FwOtaError.REVERTED: FirmwareErrorCode.NODE_REVERTED,
    # Not a failure while it lasts: the node runs the new core and is fetching
    # the previous one; the rollout holds it (rules/self_recovery.py).
    FwOtaError.REVERT_PENDING: FirmwareErrorCode.AWAITING_PREVIOUS,
    FwOtaError.SIGNATURE_REFUSED: FirmwareErrorCode.SIGNATURE_REFUSED,
}


def map_fw_ota_error(raw: int) -> tuple[FirmwareErrorCode, str]:
    """Map a raw fw*err wire value to (FirmwareErrorCode, firmware reason name)."""
    try:
        fw_err = FwOtaError(raw)
    except ValueError:
        return FirmwareErrorCode.UNKNOWN, f"unrecognized fw_ota_err {raw}"
    code = FW_OTA_ERROR_TO_CODE.get(fw_err, FirmwareErrorCode.UNKNOWN)
    return code, fw_err.name.lower()


# Boundary mapping from the node-reported application install failure (app.err,
# app_err_t) onto FirmwareErrorCode, with whether another attempt at the *same*
# bundle can be expected to go differently. A transport or slot failure can; a
# bundle the node refused or an application that failed its trial will fail the
# same way again, so those are not retried automatically (an operator retry
# still can). The raw reason is preserved in the message.
APP_ERROR_TO_CODE: dict[AppError, tuple[FirmwareErrorCode, bool]] = {
    AppError.NOT_FOUND: (FirmwareErrorCode.BUNDLE_NOT_FOUND, False),
    AppError.NET: (FirmwareErrorCode.TIMEOUT_STALL, True),
    AppError.SLOT: (FirmwareErrorCode.SYNC_ERROR, True),
    AppError.BAD_BUNDLE: (FirmwareErrorCode.BUNDLE_REJECTED, False),
    AppError.INCOMPATIBLE: (FirmwareErrorCode.BUNDLE_REJECTED, False),
    AppError.UNPACK: (FirmwareErrorCode.SYNC_ERROR, True),
    AppError.TRIAL_CRASH: (FirmwareErrorCode.APP_TRIAL_FAILED, False),
    AppError.TRIAL_EXIT: (FirmwareErrorCode.APP_TRIAL_FAILED, False),
    AppError.TRIAL_TIMEOUT: (FirmwareErrorCode.APP_TRIAL_FAILED, False),
    # A reset during the trial may be the power, not the application.
    AppError.TRIAL_RESET: (FirmwareErrorCode.APP_TRIAL_FAILED, True),
    AppError.BAD_GOAL: (FirmwareErrorCode.BUNDLE_REJECTED, False),
    # Losses, not failures: the node fetches its goal again by itself.
    AppError.FS_FORMATTED: (FirmwareErrorCode.SYNC_ERROR, True),
    AppError.DAMAGED: (FirmwareErrorCode.SYNC_ERROR, True),
    AppError.SLOT_TAKEN: (FirmwareErrorCode.SYNC_ERROR, True),
    # The bundle runs, and fails: the same bundle will loop again.
    AppError.CRASH_LOOP: (FirmwareErrorCode.APP_CRASH_LOOP, False),
    # A secure node's signature refusals: the same bundle is refused again
    # until it is signed by the node's site key, or the node is given one.
    AppError.UNSIGNED: (FirmwareErrorCode.SIGNATURE_REFUSED, False),
    AppError.BAD_SIGNATURE: (FirmwareErrorCode.SIGNATURE_REFUSED, False),
    AppError.NO_SITE_KEY: (FirmwareErrorCode.SIGNATURE_REFUSED, False),
}


def map_app_error(raw: int) -> tuple[FirmwareErrorCode, str, bool]:
    """Map a raw app.err wire value to (FirmwareErrorCode, reason name, retryable)."""
    try:
        app_err = AppError(raw)
    except ValueError:
        return FirmwareErrorCode.UNKNOWN, f"unrecognized app_err {raw}", True
    code, retryable = APP_ERROR_TO_CODE.get(app_err, (FirmwareErrorCode.UNKNOWN, True))
    return code, app_err.name.lower(), retryable
