# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""An in-memory ``LearnedSchemaRepoPort``, for tests of the core service."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.core.firmware.learned.ports import StoredBundle, StoredSchema


class InMemoryLearnedSchemaRepo:
    def __init__(self) -> None:
        self.schemas: dict[str, StoredSchema] = {}
        self.bundles: dict[str, StoredBundle] = {}
        self.sets: dict[str, dict[int, str]] = {}
        self.reads = 0

    def has_bundle(self, bundle_sha: str) -> bool:
        return bundle_sha in self.bundles

    def add_bundle(self, bundle: StoredBundle, schemas: list[StoredSchema]) -> bool:
        if bundle.bundle_sha in self.bundles:
            return False
        for s in schemas:
            self.schemas.setdefault(s.schema_sha, s)
        self.bundles[bundle.bundle_sha] = bundle
        self.sets[bundle.bundle_sha] = {s.set_key: s.schema_sha for s in schemas}
        return True

    def bundles_with_prefix(self, prefix: str) -> list[str]:
        return [sha for sha in self.bundles if sha.startswith(prefix)]

    def bundles_for(self, app: str, version: str) -> list[str]:
        rows = [b for b in self.bundles.values() if (b.app, b.version) == (app, version)]
        return [b.bundle_sha for b in sorted(rows, key=lambda b: b.uploaded_at, reverse=True)]

    def bundle(self, bundle_sha: str) -> StoredBundle | None:
        self.reads += 1
        return self.bundles.get(bundle_sha)

    def schemas_of(self, bundle_sha: str) -> list[StoredSchema]:
        return [self.schemas[sha] for _, sha in sorted(self.sets.get(bundle_sha, {}).items())]
