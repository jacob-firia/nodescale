# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Filesystem firmware provider (infrastructure I/O implementation).

FirmwareProvider (Protocol) and InMemoryFirmwareProvider live in
src.core.firmware.firmware_provider — import them from there directly.
FilesystemFirmwareProvider is defined here because it performs real I/O
(directory scanning, file reads) that belongs in the infrastructure layer.
"""

import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Optional

from src.core.firmware.constants import (
    APP_PROCESSOR,
    BUNDLE_FILENAME_PATTERN,
    FIRMWARE_FILENAME_PATTERN,
)
from src.core.firmware.rules.bundle_rules import signed_form_path
from src.core.firmware.rules.library_kinds import LIBRARY_KINDS


class FilesystemFirmwareProvider:
    """Filesystem-based firmware provider.

    Scans a TFTP root directory for firmware files matching the pattern:
    {processor}-v{major}_{minor}.gbl

    Examples:
        - main-v1_0.gbl -> processor="main", version="1.0"
        - coproc-v0_3.gbl -> processor="coproc", version="0.3"

    and for application bundles, {app}-{version}.fpk:
        - envsensor-0.3.0.fpk -> processor="app", version="envsensor@0.3.0"

    and for each kind a pack registers, {kind}-v{major}_{minor}.bin:
        - board-v1_4.bin -> processor="board", version="1.4"
    """

    FILENAME_PATTERN = FIRMWARE_FILENAME_PATTERN
    _SCAN_TTL_SEC = 30.0

    def __init__(self, tftp_root: Path | None = None) -> None:
        """Initialize filesystem provider.

        Args:
            tftp_root: Root directory containing firmware files.
                       Defaults to FIRMWARE_TFTP_ROOT from config.
        """
        if tftp_root is None:
            from src.infrastructure.config import get_settings

            tftp_root = Path(get_settings().FIRMWARE_TFTP_ROOT)
        self._tftp_root = tftp_root
        self._scan_cache: dict[str, dict[str, Path]] | None = None
        self._scan_cache_time: float = 0.0

    def _scan_firmware_files(self) -> dict[str, dict[str, Path]]:
        """Scan TFTP root for firmware files.

        Results are cached for up to ``_SCAN_TTL_SEC`` seconds to avoid
        repeated directory reads on every ``has_firmware``, ``get_available_versions``,
        and ``get_firmware_size`` call.

        Returns:
            Nested dict mapping processor -> version -> path
        """
        now = time.monotonic()
        if self._scan_cache is not None and (now - self._scan_cache_time) < self._SCAN_TTL_SEC:
            return self._scan_cache

        result: dict[str, dict[str, Path]] = {}

        if not self._tftp_root.exists():
            return result

        for file_path in self._tftp_root.iterdir():
            if not file_path.is_file():
                continue

            bundle = BUNDLE_FILENAME_PATTERN.match(file_path.name)
            if bundle:
                result.setdefault(APP_PROCESSOR, {})[f"{bundle.group('app')}@{bundle.group('version')}"] = file_path
                continue

            library = LIBRARY_KINDS.parse(file_path.name)
            if library:
                result.setdefault(library[0].name, {})[library[1]] = file_path
                continue

            match = self.FILENAME_PATTERN.match(file_path.name)
            if not match:
                continue

            processor = match.group("processor")
            major = match.group("major")
            minor = match.group("minor")
            version = f"{major}.{minor}"

            if processor not in result:
                result[processor] = {}
            result[processor][version] = file_path

        self._scan_cache = result
        self._scan_cache_time = now
        return result

    def get_available_versions(self, processor: str) -> list[str]:
        """Get list of available firmware versions for a processor."""
        firmware_map = self._scan_firmware_files()
        if processor not in firmware_map:
            return []
        return list(firmware_map[processor].keys())

    def has_firmware(self, processor: str, version: str) -> bool:
        """Check if a specific firmware version is available."""
        firmware_map = self._scan_firmware_files()
        if processor not in firmware_map:
            return False
        return version in firmware_map[processor]

    def get_firmware_path(self, processor: str, version: str) -> Optional[Path]:
        """Get path to firmware file if it exists."""
        firmware_map = self._scan_firmware_files()
        if processor not in firmware_map:
            return None
        return firmware_map[processor].get(version)

    def get_firmware_size(self, processor: str, version: str) -> Optional[int]:
        """Get size of firmware file in bytes."""
        path = self.get_firmware_path(processor, version)
        if path is None or not path.exists():
            return None
        return path.stat().st_size

    def get_firmware_mtime(self, processor: str, version: str) -> Optional[datetime]:
        """Get the file's last-modified time as a UTC datetime.

        The mtime is set by the atomic ``temp file → rename`` write performed
        by the firmware upload command, so for newly-uploaded files it
        accurately reflects the upload completion time. Files placed by
        out-of-band tooling (rsync, manual cp) reflect their copy time, which
        is still operationally meaningful (it tells the operator when this
        ``.gbl`` last appeared in the TFTP root).
        """
        path = self.get_firmware_path(processor, version)
        if path is None or not path.exists():
            return None
        return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)

    def invalidate_scan_cache(self) -> None:
        """Drop the cached directory scan so the next read re-scans the TFTP root.

        Call this after any out-of-band mutation of the TFTP directory
        (uploads, deletes, manual file drops) so ``get_available_versions``
        and friends reflect the current filesystem state without waiting for
        the ``_SCAN_TTL_SEC`` TTL to expire.
        """
        self._scan_cache = None

    def delete_firmware(self, processor: str, version: str) -> bool:
        """Delete a firmware file. Returns True if it existed and was removed."""
        path = self.get_firmware_path(processor, version)
        if path is None:
            return False
        # Verify path is within tftp_root (defense in depth)
        try:
            path.resolve().relative_to(self._tftp_root.resolve())
        except ValueError:
            return False
        try:
            path.unlink()
        except FileNotFoundError:
            return False
        signed = signed_form_path(path)
        if signed is not None:
            # The signed form the upload wrote beside it goes with it.
            signed.unlink(missing_ok=True)
        # Invalidate the scan cache so the deletion is reflected immediately.
        self.invalidate_scan_cache()
        return True
