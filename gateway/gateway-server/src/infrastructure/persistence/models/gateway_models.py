# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SQLAlchemy models for gateway feature.

Models live in feature directories.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import Boolean, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class GatewaySettingsModel(Base):
    """Gateway settings database model.

    Stores the site's location, timezone, name and notes, its display
    units and the view-model cache switch. Singleton model (single row per
    database).
    """

    __tablename__ = "gateway_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    # MQTT broker columns the baseline revision created. Nothing reads or
    # writes them: the gateway keeps no MQTT settings, and a pack that talks
    # to a broker has its own configuration. They stay mapped, with no
    # default, so the model matches the table until a revision drops them; a
    # row may still hold an encrypted broker password, which the diagnostics'
    # query guard keeps out of reach (``mqtt_password``).
    mqtt_provider: Mapped[str | None] = mapped_column(String, nullable=True)
    mqtt_broker_url: Mapped[str | None] = mapped_column(String, nullable=True)
    mqtt_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mqtt_username: Mapped[str | None] = mapped_column(String, nullable=True)
    mqtt_password: Mapped[str | None] = mapped_column(String, nullable=True)
    mqtt_tls_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    mqtt_client_id: Mapped[str | None] = mapped_column(String, nullable=True)

    # Location and Timezone Configuration
    gateway_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    gateway_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    gateway_timezone: Mapped[str | None] = mapped_column(String, nullable=True)
    site_name: Mapped[str | None] = mapped_column(String, nullable=True)
    # One editable paragraph about the site: contacts, gate codes, "the north
    # access road floods after rain". A column rather than a table because there
    # is exactly one of it — modelling it as a one-row table
    # would buy nothing and cost every reader a join. Per-device notes are the
    # log-shaped sibling and live in ``device_notes``.
    #
    # Nullable with no default: "nobody has written one" and "it is empty" are
    # the same fact here, and an empty string would make the card render as
    # edited-then-cleared.
    site_notes: Mapped[str | None] = mapped_column(String, nullable=True)

    # Display units
    temperature_unit: Mapped[str] = mapped_column(String, default="C")  # 'C' or 'F'
    length_unit: Mapped[str] = mapped_column(String, default="m")  # 'm' or 'ft'

    # View model cache
    view_model_cache_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=sa.text("1"),
        nullable=False,
    )


class MeshTuningModel(Base):
    """One radio's tuning: how the gateway polls and advertises on the mesh it runs.

    A row per radio, created when its tuning is first saved. A null column has
    no stored value, and the tuning's default applies
    (``MeshTuning`` in ``src/core/gateway/use_cases/schemas/mesh_config_schemas.py``).
    """

    __tablename__ = "mesh_tuning"
    radio: Mapped[str] = mapped_column(String, primary_key=True)
    polling_interval: Mapped[int | None] = mapped_column(Integer, nullable=True)  # seconds
    advertisement_interval: Mapped[int | None] = mapped_column(Integer, nullable=True)  # seconds
    offline_timeout: Mapped[int | None] = mapped_column(Integer, nullable=True)  # seconds
    rpc_timeout: Mapped[int | None] = mapped_column(Integer, nullable=True)  # seconds
    max_failed_polls: Mapped[int | None] = mapped_column(Integer, nullable=True)  # count
