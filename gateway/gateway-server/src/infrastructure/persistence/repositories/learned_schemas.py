# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Repository for the feature sets learned from application bundles.

Holds a session_factory; each call opens a short-lived session, as
``NodeLogRepository`` does. Implements ``LearnedSchemaRepoPort``.
"""

from __future__ import annotations

from collections.abc import Callable  # noqa: TC003
from typing import TYPE_CHECKING

from src.core.firmware.learned.ports import StoredBundle, StoredSchema
from src.core.shared import clock

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class LearnedSchemaRepository:
    """Reads and writes ``learned_schema``, ``learned_bundle`` and ``learned_bundle_set``."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def has_bundle(self, bundle_sha: str) -> bool:
        from src.infrastructure.persistence.models.learned_schema_model import LearnedBundleModel

        session = self._session_factory()
        try:
            return session.get(LearnedBundleModel, bundle_sha) is not None
        finally:
            session.close()

    def add_bundle(self, bundle: StoredBundle, schemas: list[StoredSchema]) -> bool:
        from sqlalchemy.dialects.sqlite import insert

        from src.infrastructure.persistence.models.learned_schema_model import (
            LearnedBundleModel,
            LearnedBundleSetModel,
            LearnedSchemaModel,
        )

        session = self._session_factory()
        try:
            if session.get(LearnedBundleModel, bundle.bundle_sha) is not None:
                return False
            now = clock.epoch()
            for s in schemas:
                session.execute(
                    insert(LearnedSchemaModel)
                    .values(
                        schema_sha=s.schema_sha, set_key=s.set_key, set_name=s.set_name, blob=s.blob, first_seen=now
                    )
                    .on_conflict_do_nothing(index_elements=["schema_sha"])
                )
            session.add(
                LearnedBundleModel(
                    bundle_sha=bundle.bundle_sha,
                    app=bundle.app,
                    version=bundle.version,
                    pack=bundle.pack,
                    spec=bundle.spec,
                    uploaded_at=bundle.uploaded_at,
                )
            )
            session.flush()
            session.add_all(
                LearnedBundleSetModel(bundle_sha=bundle.bundle_sha, set_key=s.set_key, schema_sha=s.schema_sha)
                for s in schemas
            )
            session.commit()
            return True
        finally:
            session.close()

    def bundles_with_prefix(self, prefix: str) -> list[str]:
        from src.infrastructure.persistence.models.learned_schema_model import LearnedBundleModel

        session = self._session_factory()
        try:
            rows = (
                session.query(LearnedBundleModel.bundle_sha)
                .filter(LearnedBundleModel.bundle_sha.startswith(prefix, autoescape=True))
                .all()
            )
            return [r[0] for r in rows]
        finally:
            session.close()

    def bundles_for(self, app: str, version: str) -> list[str]:
        from src.infrastructure.persistence.models.learned_schema_model import LearnedBundleModel

        session = self._session_factory()
        try:
            rows = (
                session.query(LearnedBundleModel.bundle_sha)
                .filter(LearnedBundleModel.app == app, LearnedBundleModel.version == version)
                .order_by(LearnedBundleModel.uploaded_at.desc())
                .all()
            )
            return [r[0] for r in rows]
        finally:
            session.close()

    def bundle(self, bundle_sha: str) -> StoredBundle | None:
        from src.infrastructure.persistence.models.learned_schema_model import LearnedBundleModel

        session = self._session_factory()
        try:
            row = session.get(LearnedBundleModel, bundle_sha)
            if row is None:
                return None
            return StoredBundle(
                bundle_sha=row.bundle_sha,
                app=row.app,
                version=row.version,
                pack=row.pack,
                spec=bytes(row.spec) if row.spec is not None else None,
                uploaded_at=row.uploaded_at,
            )
        finally:
            session.close()

    def schemas_of(self, bundle_sha: str) -> list[StoredSchema]:
        from src.infrastructure.persistence.models.learned_schema_model import LearnedBundleSetModel, LearnedSchemaModel

        session = self._session_factory()
        try:
            rows = (
                session.query(LearnedSchemaModel)
                .join(LearnedBundleSetModel, LearnedBundleSetModel.schema_sha == LearnedSchemaModel.schema_sha)
                .filter(LearnedBundleSetModel.bundle_sha == bundle_sha)
                .order_by(LearnedBundleSetModel.set_key)
                .all()
            )
            return [StoredSchema(r.schema_sha, r.set_key, r.set_name, bytes(r.blob)) for r in rows]
        finally:
            session.close()
