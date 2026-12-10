# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Firmware provider protocol and in-memory implementation.

Canonical location for FirmwareProvider protocol and InMemoryFirmwareProvider.
FilesystemFirmwareProvider lives in src.infrastructure.providers.firmware.firmware_provider.
"""

import tempfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Optional, Protocol

from src.core.firmware.constants import FIRMWARE_FILE_EXTENSION


class FirmwareProvider(Protocol):
    """Protocol for accessing firmware files for OTA updates."""

    def get_available_versions(self, processor: str) -> list[str]:
        """Get list of available firmware versions for a processor.

        Args:
            processor: an image target's id ("main"), or "app"

        Returns:
            List of version strings (e.g., ["1.0", "1.1", "2.0"])
        """
        ...

    def has_firmware(self, processor: str, version: str) -> bool:
        """Check if a specific firmware version is available.

        Args:
            processor: an image target's id ("main"), or "app"
            version: Version string (e.g., "1.0")

        Returns:
            True if firmware is available, False otherwise
        """
        ...

    def get_firmware_path(self, processor: str, version: str) -> Optional[Path]:
        """Get path to firmware file if it exists.

        Args:
            processor: an image target's id ("main"), or "app"
            version: Version string (e.g., "1.0")

        Returns:
            Path to firmware file, or None if not available
        """
        ...

    def get_firmware_size(self, processor: str, version: str) -> Optional[int]:
        """Get size of firmware file in bytes.

        Args:
            processor: an image target's id ("main"), or "app"
            version: Version string (e.g., "1.0")

        Returns:
            Size in bytes, or None if not available
        """
        ...

    def get_firmware_mtime(self, processor: str, version: str) -> Optional[datetime]:
        """Get the last-modified timestamp of a firmware file as a UTC datetime.

        For filesystem-backed providers this is the file's mtime — set by the
        atomic `temp file → rename` write in the upload command, so it
        reflects when the bytes were last written. For in-memory providers
        used in tests this is whatever value was passed to ``add_version``
        (defaults to the current time at insertion).

        Args:
            processor: an image target's id ("main"), or "app"
            version: Version string (e.g., "1.0")

        Returns:
            Timezone-aware UTC datetime, or None if not available.
        """
        ...

    def delete_firmware(self, processor: str, version: str) -> bool:
        """Delete a firmware version.

        Args:
            processor: an image target's id ("main"), or "app"
            version: Version string (e.g., "1.0")

        Returns:
            True if firmware was deleted, False if it didn't exist.
        """
        ...


class InMemoryFirmwareProvider:
    """In-memory firmware provider for testing.

    Stores firmware version metadata without actual files.
    Useful for unit tests and mock scenarios.
    """

    def __init__(self) -> None:
        self._versions: defaultdict[str, dict[str, dict[str, Any]]] = defaultdict(dict)

    def add_version(
        self,
        processor: str,
        version: str,
        size_bytes: int = 65536,
        uploaded_at: Optional[datetime] = None,
    ) -> None:
        """Add a firmware version for testing.

        Args:
            processor: an image target's id ("main"), or "app"
            version: Version string (e.g., "1.0")
            size_bytes: Simulated file size in bytes (default 64KB)
            uploaded_at: Simulated upload timestamp. Defaults to ``datetime.now(UTC)``
                so tests opting into mtime semantics get a sensible default
                without having to construct one explicitly.
        """
        self._versions[processor][version] = {
            "size_bytes": size_bytes,
            "uploaded_at": uploaded_at if uploaded_at is not None else datetime.now(UTC),
        }

    def remove_version(self, processor: str, version: str) -> None:
        """Remove a firmware version.

        Args:
            processor: an image target's id ("main"), or "app"
            version: Version string to remove
        """
        if processor in self._versions:
            self._versions[processor].pop(version, None)

    def get_available_versions(self, processor: str) -> list[str]:
        """Get list of available firmware versions for a processor."""
        if processor not in self._versions:
            return []
        return list(self._versions[processor].keys())

    def has_firmware(self, processor: str, version: str) -> bool:
        """Check if a specific firmware version is available."""
        if processor not in self._versions:
            return False
        return version in self._versions[processor]

    def get_firmware_path(self, processor: str, version: str) -> Optional[Path]:
        """Get path to firmware file for an in-memory version.

        Writes the simulated firmware content to a temporary file on first call
        and caches the path for subsequent calls. Returns None if the version
        does not exist.

        The temporary file is created with ``delete=False`` so callers can open
        it after this method returns. Callers are responsible for deleting the
        file when they are done with it; use ``delete_firmware`` to clean up
        both the metadata and the temp file.
        """
        if processor not in self._versions:
            return None
        version_info = self._versions[processor].get(version)
        if version_info is None:
            return None

        # Return cached temp path if it still exists on disk.
        cached: Optional[Path] = version_info.get("tmp_path")
        if cached is not None and cached.exists():
            return cached

        # Write simulated firmware bytes to a new temp file.
        size_bytes: int = version_info.get("size_bytes", 0)
        with tempfile.NamedTemporaryFile(delete=False, suffix=FIRMWARE_FILE_EXTENSION) as tmp:
            tmp.write(b"\x00" * size_bytes)
            tmp_path = Path(tmp.name)

        version_info["tmp_path"] = tmp_path
        return tmp_path

    def get_firmware_size(self, processor: str, version: str) -> Optional[int]:
        """Get size of firmware file in bytes."""
        if processor not in self._versions:
            return None
        version_info = self._versions[processor].get(version)
        if version_info is None:
            return None
        return version_info.get("size_bytes")

    def get_firmware_mtime(self, processor: str, version: str) -> Optional[datetime]:
        """Get the simulated upload timestamp for an in-memory version."""
        if processor not in self._versions:
            return None
        version_info = self._versions[processor].get(version)
        if version_info is None:
            return None
        return version_info.get("uploaded_at")

    def delete_firmware(self, processor: str, version: str) -> bool:
        """Delete a firmware version. Returns True if it existed.

        Also removes the associated temporary file created by ``get_firmware_path``,
        if one was generated.
        """
        if processor not in self._versions:
            return False
        if version not in self._versions[processor]:
            return False
        version_info = self._versions[processor].pop(version)
        tmp_path: Optional[Path] = version_info.get("tmp_path")
        if tmp_path is not None:
            import contextlib

            with contextlib.suppress(OSError):
                tmp_path.unlink(missing_ok=True)
        return True
