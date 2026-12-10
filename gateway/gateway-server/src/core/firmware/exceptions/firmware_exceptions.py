# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Firmware domain exceptions.

Plain Exception subclasses — no HTTP awareness. HTTP translation lives
in src.infrastructure.errors.handler_registrations.
"""

from __future__ import annotations


def firmware_label(processor: str, version: str) -> str:
    """How a library entry is named in a message: "main v1.2", or "app envsensor@0.3.0"."""
    return f"{processor} {version}" if processor == "app" else f"{processor} v{version}"


class FirmwareError(Exception):
    """Base exception for firmware operations."""


class FirmwareVersionNotFoundError(FirmwareError):
    """Raised when a firmware version does not exist for a processor."""

    def __init__(self, processor: str, version: str) -> None:
        self.processor = processor
        self.version = version
        super().__init__(f"Firmware {firmware_label(processor, version)} not found")


class FirmwareVersionInUseError(FirmwareError):
    """Raised when firmware is referenced by an active rollout and cannot be deleted."""

    def __init__(self, processor: str, version: str) -> None:
        self.processor = processor
        self.version = version
        super().__init__(f"Cannot delete {firmware_label(processor, version)}: referenced by an active rollout")


class FirmwareVersionRetainedError(FirmwareVersionInUseError):
    """Raised when an open rollout replaced this firmware: a node that rejects the
    new core fetches the one it replaced back from the gateway (self-recovery)."""

    def __init__(self, processor: str, version: str) -> None:
        super().__init__(processor, version)
        self.args = (
            f"Cannot delete {firmware_label(processor, version)}: an open rollout replaced it, and a node "
            "that rejects the new core fetches it back from the gateway; delete it once the rollout ends",
        )


class FirmwareDeleteRefusedError(FirmwareError):
    """Raised when a delete operation fails at the storage layer."""

    def __init__(self, processor: str, version: str) -> None:
        self.processor = processor
        self.version = version
        super().__init__(f"Failed to delete firmware {firmware_label(processor, version)}")
