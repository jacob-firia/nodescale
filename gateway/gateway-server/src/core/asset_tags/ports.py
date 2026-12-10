# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Port interfaces for the asset_tags bounded context."""

from __future__ import annotations

from typing import Any, Optional, Protocol, runtime_checkable


@runtime_checkable
class AssetTagRepoPort(Protocol):
    """Read and persist commissioned asset-tag rows.

    Concrete: src/infrastructure/persistence/repositories/
        asset_tag_repository.py::AssetTagRepository.
    """

    def get(self, mac: str) -> Any: ...

    def list_all(self) -> list[Any]: ...

    def upsert(self, mac: str, *, type: str, label: Optional[str]) -> Any: ...

    def delete(self, mac: str) -> None: ...


@runtime_checkable
class AssetTagSettingsRepoPort(Protocol):
    """Read and update the gateway's one asset-tag settings row.

    Concrete: src/infrastructure/persistence/repositories/
        asset_tag_settings_repository.py::AssetTagSettingsRepository.
    """

    def get_or_create_default(self) -> Any: ...

    def update(
        self,
        *,
        gw_rssi_threshold_dbm: Optional[float] = None,
        tag_control_enabled: Optional[bool] = None,
        activation_dwell_sec: Optional[int] = None,
        clearout_grace_sec: Optional[int] = None,
        identify_lamp_enabled: Optional[bool] = None,
    ) -> Any:
        """Set each field given, leave the rest; the saved row."""
        ...
