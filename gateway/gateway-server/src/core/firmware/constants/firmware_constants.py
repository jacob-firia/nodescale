# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Constants for firmware OTA updates."""

import re
from enum import IntEnum

from src.mesh import bundle_limits

# The firmware library's own kind: "app", the application bundles (.fpk) a node
# runs on its core. A bundle's library version is "<app>@<version>" (e.g.
# "envsensor@0.3.0"): the same string the node reports in app.cur and the
# gateway writes to app.set. The .gbl images' kinds are the chips the product's
# packs list (src/core/firmware/rules/image_targets.py). A pack may register more
# kinds, which the library stores and serves but never rolls out
# (src/core/firmware/rules/library_kinds.py).
APP_PROCESSOR = "app"
FIRMWARE_FILE_EXTENSION = ".gbl"
BUNDLE_FILE_EXTENSION = ".fpk"
# The form the gateway signed, beside the original: a core that reads signatures
# asks for it first (firmware/core/ota/bundle.h), an older core never does.
BUNDLE_SIGNED_EXTENSION = ".sfpk"

# Firmware filename pattern: {processor}-v{major}_{minor}.gbl, the processor
# an image target's id (src/core/firmware/rules/image_targets.py).
FIRMWARE_FILENAME_PATTERN = re.compile(
    r"^(?P<processor>[a-z0-9]+)-v(?P<major>\d+)_(?P<minor>\d+)" + re.escape(FIRMWARE_FILE_EXTENSION) + r"$"
)

# Application bundle file name: <app>-<version>.fpk, served from the same TFTP
# root as the .gbl images. An application name is [a-z0-9_] (no '-'), so the
# first '-' separates it from the version, which may itself carry '-'.
# Every limit is shared/spec/bundle_limits.py's, which the bundle tool and `nodescale app
# check` read too.
BUNDLE_APP_PATTERN = bundle_limits.APP_NAME
BUNDLE_VERSION_PATTERN = bundle_limits.VERSION
_APP = bundle_limits.APP_NAME.pattern[1:-1]
_VERSION = bundle_limits.VERSION.pattern[1:-1]
# A bundle's "pack": the namespace its own feature-set keys are read in; "" or absent for none.
BUNDLE_PACK_PATTERN = re.compile(rf"^(?:{bundle_limits.PACK.pattern[1:-1]})?$")
BUNDLE_FILENAME_PATTERN = re.compile(
    rf"^(?P<app>{_APP})-(?P<version>{_VERSION})" + re.escape(BUNDLE_FILE_EXTENSION) + r"$"
)
# A bundle's library version and the app.set/app.cur value: "<app>@<version>".
BUNDLE_ID_PATTERN = re.compile(rf"^(?P<app>{_APP})@(?P<version>{_VERSION})$")

# Bundle format (firmware/core/ota/bundle.h): "FPK1", a 32-bit little-endian
# header length, the CBOR header, the files' bodies, and a trailing SHA-256 over
# everything before it.
BUNDLE_MAGIC = bundle_limits.MAGIC
BUNDLE_PREFIX_LEN = bundle_limits.PREFIX_LEN
BUNDLE_HASH_LEN = bundle_limits.HASH_LEN
BUNDLE_SIG_P256 = bundle_limits.SIG_P256  # the header's "sig": an ECDSA P-256 signature of the hash, r then s
BUNDLE_SIG_LEN = bundle_limits.SIG_LEN  # its length after the hash
BUNDLE_HEADER_MAX = bundle_limits.HEADER_MAX
BUNDLE_MAX_FILES = bundle_limits.MAX_FILES
BUNDLE_MIN_FILE_SIZE_BYTES = BUNDLE_PREFIX_LEN + 1 + BUNDLE_HASH_LEN

# GBL file format: first 4 bytes are the Header Tag ID (little-endian 0x03A617EB).
# Reference: the upstream Gecko Bootloader User's Guide (GSDK 4.0+), Section 2 (GBL File Format).
GBL_HEADER_MAGIC = b"\xeb\x17\xa6\x03"

# Minimum valid GBL file size: header tag (8 + ≥8 bytes) + end tag (12 bytes) = ~28 bytes.
# Use 32 as a conservative floor.
FIRMWARE_MIN_FILE_SIZE_BYTES = 32

# Bootloader-wedge watchdog (gateway-side mitigation for the coprocessor OTA wedge).
#
# The main SoC's firmware reports a target's current version as -101.0
# when that chip is in bootloader mode awaiting a DFU image transfer. The
# codec's round(float(v), 1) preserves this sentinel exactly (-101.0
# round-trips cleanly through float64).
#
# When a device acks the OTA trigger but a fed target stays at -101.0 with
# progress 0 for longer than BOOTLOADER_WEDGE_TIMEOUT_SEC, the main SoC's
# UART-RPC DFU state machine has wedged before delivering the first chunk
# (the coprocessor's bootloader has a hardcoded 5s RPC_IDLE_TIMEOUT_S and the main SoC
# has no per-RPC watchdogs). The state-sync watchdog flags this as a
# retryable failure so the existing auto-retry path can re-trigger fast,
# rather than waiting out the much-longer stall_timeout_sec.
BOOTLOADER_VERSION_SENTINEL: float = -101.0
BOOTLOADER_WEDGE_TIMEOUT_SEC: int = 60

# What a rollout uses when it is created without the value: how long a
# processor may go without progress, how many nodes update at once, and how
# long a stage waits for its nodes to arm before the commit goes to those
# that have.
DEFAULT_ROLLOUT_STALL_TIMEOUT_SEC = 1800
DEFAULT_ROLLOUT_MAX_CONCURRENT = 10
DEFAULT_ROLLOUT_ARM_TIMEOUT_SEC = 600

# How often a rollout, and a multicast update, looks at its nodes (seconds).
ORCHESTRATION_INTERVAL = 5

# How long to wait for a node to rejoin the mesh after the commit signal was
# written, measured from the commit itself. On a large mesh the rejoin — not the
# download and not the flash write — is the longest step of an update, so this
# is generous by design; expiry is not a verdict on the update (see
# CONNECTIVITY_CAUSED_CODES), it only stops the active wait. Overridable per
# gateway via FirmwareSettings.commit_rejoin_timeout_sec.
COMMIT_REJOIN_TIMEOUT_SEC = 1800

# Minimum interval between re-sends of the main SoC commit signal to one node.
# A node that comes back still armed on the old version needs another commit,
# but at rejoin cadence — not at orchestration cadence.
COMMIT_REARM_DELAY_SEC = 240


class FwOtaState(IntEnum):
    """Firmware-reported OTA state (each image target's state property).

    Wire values of ``fw_ota_state_t`` in ``shared/features_desc.py`` — the
    device reports what it is doing; the goal properties stay gateway-owned
    goals the firmware never writes. Alignment with features_desc is asserted by
    tests/unit/core/firmware/test_fw_ota_report_alignment.py.
    """

    IDLE = 0
    DOWNLOADING = 1
    ARMED = 2
    COMMITTING = 3
    ERROR = 4


class FwOtaError(IntEnum):
    """Firmware-reported OTA failure reason (each image target's error property).

    Wire values of ``fw_ota_err_t`` in ``shared/features_desc.py``;
    meaningful when the matching fw*sta reports ``FwOtaState.ERROR``.
    """

    NONE = 0
    ERASE_FAILED = 1
    WRITE_FAILED = 2
    VERIFY_FAILED = 3
    TFTP_ERROR = 4
    STALL_RETRIES_EXHAUSTED = 5
    COPROC_RPC_FAILED = 6
    SLOT_BUSY = 7
    # The node's self-recovery: the new core never confirmed (coprocessor link and
    # registration), so the node reinstalled the previous one, or is still
    # trying to fetch it.
    REVERTED = 8
    REVERT_PENDING = 9
    SIGNATURE_REFUSED = 10


class AppState(IntEnum):
    """Application bundle state the node reports (app.sta).

    Wire values of ``app_state_t`` in ``shared/features_core.py``. DOWNLOADING
    through TRIAL say the node took the goal in ``app.set`` and is working on
    it; ACTIVE with ``app.cur`` equal to the goal is done; FAILED means the goal
    was rolled back (``app.err`` says why) and the node will not try it again
    until ``app.set`` changes.
    """

    IDLE = 0
    DOWNLOADING = 1
    VERIFYING = 2
    INSTALLING = 3
    TRIAL = 4
    ACTIVE = 5
    FAILED = 6
    CRASHED = 7
    STOPPED = 8
    STAGED = 9
    """Enrolled (``app.set = "-<app>@<version>"``): that bundle is held in the slot,
    received by multicast; a goal naming it installs it with no download."""
    HOLD = 10
    """The application's safe hold runs in its place; ``app.err`` says why. In a
    crash loop (``AppError.CRASH_LOOP``) ``cur`` still names the application and
    ``app.holdTry`` counts the hourly runs the hold has given it."""


#: States in which the node is installing the goal it was given.
APP_WORKING_STATES = frozenset({AppState.DOWNLOADING, AppState.VERIFYING, AppState.INSTALLING, AppState.TRIAL})


class AppError(IntEnum):
    """Why installing ``app.set`` failed (app.err); ``app_err_t`` in features_core.py.

    FS_FORMATTED and DAMAGED are not install failures: the node reports them,
    beside IDLE, when it lost the application it had (a format, counted in
    ``app.fsFmt``, or a bundle whose files fail their CRC-32), and fetches
    ``app.set`` again by itself. INCOMPATIBLE also appears at a VM start, for
    the installed bundle after a core update. SLOT_TAKEN is a loss too: a core
    download needed the slot's pages the application lay in, and the node
    fetches ``app.set`` again once the core is installed. CRASH_LOOP is an
    application that failed five times in a row; the node runs its safe hold.
    """

    NONE = 0
    NOT_FOUND = 1
    NET = 2
    SLOT = 3
    BAD_BUNDLE = 4
    INCOMPATIBLE = 5
    UNPACK = 6
    TRIAL_CRASH = 7
    TRIAL_EXIT = 8
    TRIAL_TIMEOUT = 9
    TRIAL_RESET = 10
    BAD_GOAL = 11
    FS_FORMATTED = 12
    DAMAGED = 13
    UNSIGNED = 14
    BAD_SIGNATURE = 15
    NO_SITE_KEY = 16
    SLOT_TAKEN = 17
    CRASH_LOOP = 18
