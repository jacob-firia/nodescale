# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What the learned-schema store keeps, and the port that keeps it.

Three kinds of row, all immutable once written and kept indefinitely: a node
may run, or roll back to, a bundle deleted from the library.

* a schema: one v1 blob, by the SHA-256 of its bytes (its identity on the wire),
  shared by every bundle that carries it;
* a bundle: one uploaded content, by its full SHA-256 (a node's ``app.hash`` is
  its first 16 hex digits), with its application, version, pack and spec.cbor;
* a bundle's set: which schema a bundle declares at each key.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class StoredSchema:
    schema_sha: str
    set_key: int
    set_name: str
    blob: bytes


@dataclass(frozen=True, slots=True)
class StoredBundle:
    bundle_sha: str
    app: str
    version: str
    pack: str
    spec: bytes | None
    uploaded_at: float


class LearnedSchemaRepoPort(Protocol):
    def has_bundle(self, bundle_sha: str) -> bool: ...

    def add_bundle(self, bundle: StoredBundle, schemas: list[StoredSchema]) -> bool:
        """Keep the bundle, its schemas (a schema already kept is shared) and which it
        declares; False, writing nothing, when the bundle is already kept."""
        ...

    def bundles_with_prefix(self, prefix: str) -> list[str]:
        """The full SHA-256 of every kept bundle whose hash starts with *prefix*."""
        ...

    def bundles_for(self, app: str, version: str) -> list[str]:
        """The full SHA-256 of every kept bundle of this application and version."""
        ...

    def bundle(self, bundle_sha: str) -> StoredBundle | None: ...

    def schemas_of(self, bundle_sha: str) -> list[StoredSchema]:
        """The schemas the bundle declares, by key."""
        ...
