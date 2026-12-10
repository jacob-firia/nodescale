# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SQLAlchemy models for the feature sets learned from application bundles.

Every row is immutable once written and kept indefinitely (``src.core.firmware.learned.ports``):
a schema by the SHA-256 of its v1 blob, a bundle by its full SHA-256, and which
schema a bundle declares at each key.
"""

from __future__ import annotations

from sqlalchemy import Float, ForeignKey, Index, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class LearnedSchemaModel(Base):
    """One v1 schema blob, shared by every bundle that carries it."""

    __tablename__ = "learned_schema"

    schema_sha: Mapped[str] = mapped_column(String, primary_key=True)
    set_key: Mapped[int] = mapped_column(Integer, nullable=False)
    set_name: Mapped[str] = mapped_column(String, nullable=False)
    blob: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    first_seen: Mapped[float] = mapped_column(Float, nullable=False)


class LearnedBundleModel(Base):
    """One uploaded bundle content that taught the gateway a set."""

    __tablename__ = "learned_bundle"
    __table_args__ = (Index("ix_learned_bundle_app_version", "app", "version"),)

    bundle_sha: Mapped[str] = mapped_column(String, primary_key=True)
    app: Mapped[str] = mapped_column(String, nullable=False)
    version: Mapped[str] = mapped_column(String, nullable=False)
    pack: Mapped[str] = mapped_column(String, nullable=False)
    spec: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    uploaded_at: Mapped[float] = mapped_column(Float, nullable=False)


class LearnedBundleSetModel(Base):
    """Which schema a bundle declares at a key."""

    __tablename__ = "learned_bundle_set"

    bundle_sha: Mapped[str] = mapped_column(String, ForeignKey("learned_bundle.bundle_sha"), primary_key=True)
    set_key: Mapped[int] = mapped_column(Integer, primary_key=True)
    schema_sha: Mapped[str] = mapped_column(String, ForeignKey("learned_schema.schema_sha"), nullable=False)
