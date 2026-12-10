# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Model registration for SQLAlchemy metadata.

Import all ORM models here so Alembic can detect them.
Called during app startup before Base.metadata.create_all().

The core models are always registered. Each pack's models are that pack's
contribution (its ``PackRegistration.orm_models``), so a caller names the
product it serves by handing over that product's packs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable


def register_models(packs: Iterable[Any]) -> None:
    """Import ORM models to register them with SQLAlchemy metadata.

    Must be called during app startup before Base.metadata.create_all().
    Imports trigger SQLAlchemy model registration via the declarative base.

    ``packs`` is the product's pack contributions (each a ``PackRegistration``):
    the core baseline is registered, then each pack's ``orm_models``. An empty
    list registers the core models alone.

    Registration is idempotent (SQLAlchemy registers a model once, at class
    definition; Python caches the import) and order-stable (fixed import order,
    then packs in registration order).
    """
    _register_core_models()
    for pack in packs:
        for entry in getattr(pack, "orm_models", ()):
            # A pack's orm_models entry is either a registrar callable (imports +
            # binds its tables) or a model class (already bound by the import that
            # built the list). Invoke the former; a class is a no-op here.
            if isinstance(entry, type):
                continue
            if callable(entry):
                entry()


def _register_core_models() -> None:
    """Register the framework's core ORM models — present in every product."""
    from src.infrastructure.persistence.models.assertion_jti_model import AssertionJtiModel  # noqa: F401
    from src.infrastructure.persistence.models.asset_tag_model import AssetTagModel  # noqa: F401
    from src.infrastructure.persistence.models.asset_tag_settings_model import AssetTagSettingsModel  # noqa: F401
    from src.infrastructure.persistence.models.device_link_model import DeviceLinkModel  # noqa: F401
    from src.infrastructure.persistence.models.device_note_model import DeviceNoteModel  # noqa: F401
    from src.infrastructure.persistence.models.firmware_models import FirmwareRollout, FirmwareUpdateBatch  # noqa: F401
    from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel  # noqa: F401
    from src.infrastructure.persistence.models.mfota_models import MfotaSession  # noqa: F401
    from src.infrastructure.persistence.models.node_models import AuditLogModel, NodeModel  # noqa: F401
    from src.infrastructure.persistence.models.overlay_model import OverlayModel  # noqa: F401
    from src.infrastructure.persistence.models.property_sync_model import PropertySyncModel  # noqa: F401
