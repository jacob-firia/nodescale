# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for src.core.firmware.ports.

Verifies that concrete adapters satisfy their port Protocols via
runtime isinstance() checks, and that the port signatures are structurally
sound (smoke-instantiation of minimal conforming objects).
"""

from typing import Any

import pytest

from src.core.firmware.ports import FirmwareProviderPort, FirmwareRolloutRepoPort

# ---------------------------------------------------------------------------
# Minimal conforming stubs
# ---------------------------------------------------------------------------


class _MinimalFirmwareProvider:
    """Smallest object that satisfies FirmwareProviderPort structurally.

    Stub method parameters are intentionally unused — they're declared
    only to give the structural protocol the right signature.
    """

    def get_available_versions(self, _processor: str) -> list[str]:
        return []

    def has_firmware(self, _processor: str, _version: str) -> bool:
        return False

    def get_firmware_path(self, _processor: str, _version: str) -> None:
        return None

    def get_firmware_size(self, _processor: str, _version: str) -> None:
        return None

    def get_firmware_mtime(self, _processor: str, _version: str) -> None:
        return None

    def delete_firmware(self, _processor: str, _version: str) -> bool:
        return False


class _MinimalFirmwareRolloutRepo:
    """Smallest object that satisfies FirmwareRolloutRepoPort structurally.

    Stub method parameters are intentionally unused — they're declared
    only to give the structural protocol the right signature.
    """

    def get_active_rollouts(self) -> list[Any]:
        return []

    def get_by_id(self, _rollout_id: str) -> None:
        return None

    def create_rollout(self, _rollout_id: str, **_kwargs: Any) -> object:
        return object()

    def finalize_rollout(self, _rollout_id: str, *, _status: str, _finalized_at: object) -> None:
        pass


# ---------------------------------------------------------------------------
# FirmwareProviderPort
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFirmwareProviderPort:
    def test_minimal_stub_satisfies_protocol(self) -> None:
        stub = _MinimalFirmwareProvider()
        assert isinstance(stub, FirmwareProviderPort)

    def test_non_conforming_object_does_not_satisfy_protocol(self) -> None:
        class _Empty:
            pass

        assert not isinstance(_Empty(), FirmwareProviderPort)

    def test_concrete_in_memory_provider_satisfies_protocol(self) -> None:
        """InMemoryFirmwareProvider (the canonical test double) must conform."""
        from src.core.firmware.use_cases.firmware_provider import InMemoryFirmwareProvider

        provider = InMemoryFirmwareProvider()
        assert isinstance(provider, FirmwareProviderPort)


# ---------------------------------------------------------------------------
# FirmwareRolloutRepoPort
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFirmwareRolloutRepoPort:
    def test_minimal_stub_satisfies_protocol(self) -> None:
        stub = _MinimalFirmwareRolloutRepo()
        assert isinstance(stub, FirmwareRolloutRepoPort)

    def test_non_conforming_object_does_not_satisfy_protocol(self) -> None:
        class _Empty:
            pass

        assert not isinstance(_Empty(), FirmwareRolloutRepoPort)

    def test_concrete_repository_satisfies_protocol(self) -> None:
        """FirmwareRolloutRepository (SQLAlchemy adapter) satisfies the port."""
        from unittest.mock import MagicMock

        from src.infrastructure.persistence.repositories.firmware_rollout_repository import (
            FirmwareRolloutRepository,
        )

        repo = FirmwareRolloutRepository(MagicMock())
        assert isinstance(repo, FirmwareRolloutRepoPort)

    def test_finalize_rollout_raises_when_id_unknown(self) -> None:
        """A missing rollout must raise LookupError, not silently succeed."""
        from unittest.mock import MagicMock

        from src.infrastructure.persistence.repositories.firmware_rollout_repository import (
            FirmwareRolloutRepository,
        )

        db = MagicMock()
        db.query.return_value.filter_by.return_value.first.return_value = None
        repo = FirmwareRolloutRepository(db)

        from datetime import UTC, datetime

        with pytest.raises(LookupError, match="not found in database"):
            repo.finalize_rollout("rollout-missing", status="completed", finalized_at=datetime.now(UTC))
