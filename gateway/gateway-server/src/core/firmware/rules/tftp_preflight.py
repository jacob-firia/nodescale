# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""TFTP root writability preflight.

Pure leaf helper: takes a Path, performs a write+unlink probe, and reports the
result. The composition root (``src/app.py`` ``_init_firmware``) calls this at
startup so a non-writable ``FIRMWARE_TFTP_ROOT`` surfaces as a degraded service
at boot instead of as an opaque HTTP 500 the first time an operator uploads
firmware. Imports only stdlib so it stays inside the core-purity boundary.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

_PROBE_FILENAME = ".gateway_write_probe"


def probe_tftp_writable(tftp_root: Path) -> tuple[bool, str | None]:
    """Probe whether ``tftp_root`` is writable.

    Creates ``tftp_root`` (and parents) if missing, then writes and unlinks a
    zero-byte probe file.

    Returns:
        ``(True, None)`` if the directory is writable; ``(False, error_message)``
        if creation or the write/unlink fails (e.g. PermissionError, OSError).
    """
    try:
        tftp_root.mkdir(parents=True, exist_ok=True)
        probe = tftp_root / _PROBE_FILENAME
        probe.write_bytes(b"")
        probe.unlink()
    except (PermissionError, OSError) as exc:
        return False, str(exc)
    else:
        return True, None
