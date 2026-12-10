# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Learning feature sets from application bundles, and finding them again.

At upload, and for every bundle already in the library at startup,
:meth:`LearnedSchemaService.add_bundle` reads the bundle's feature sets
(``core.firmware.rules.bundle_schemas``) and keeps the ones the compiled data
model does not already have. A bundle that teaches nothing (every set it
carries is compiled in, as for the products this repository builds) is not
kept, so on those gateways the store stays empty. A kept bundle is kept twice:
as uploaded, and as the signed form the gateway writes beside it
(``bundle_rules.sign_bundle``), whose hash differs because its header names the
signature. A node that installs the signed form reports that hash, so both
must name the bundle's sets.

An upload is checked first (:meth:`check_bundle`): one whose sets the learner
refuses, or which would keep a second bundle of the same application and
version with other sets, is refused with the reason. At startup learning is
best-effort: a bundle already in the library that the learner refuses stays
there and teaches nothing; the reason is logged. Kept rows never change, so
what a bundle declares is read from the store once and cached, and so is which
bundle a hash or goal names, until another bundle is kept.

:meth:`running_bundle` says which kept bundle a node runs, from its ``app``
feature set: ``app.hash`` names the running bundle, but a node on trial
reports neither ``cur`` nor ``hash`` (the firmware's ``bundle_mgr.c``), so then
its goal ``app.set`` names it, when exactly one kept bundle has that
application and version. Two kept bundles of one version (an overwrite that
changed only code or hints) declare the same sets, so the newer is used.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.core.firmware.constants import AppState
from src.core.firmware.learned.ports import StoredBundle, StoredSchema
from src.core.firmware.rules.bundle_rules import BundleError, parse_bundle_id, signed_form_sha256
from src.core.firmware.rules.bundle_schemas import LearnedSet, LearnError, learn_bundle, parse_schema_v1
from src.core.shared import clock
from src.mesh import spec_v1
from src.mesh.learned_sets import as_feature_set

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from src.core.firmware.learned.ports import LearnedSchemaRepoPort
    from src.core.firmware.rules.bundle_schemas import CompiledSets, LearnedBundle
    from src.mesh.feature_encoder import FeatureSet

log = logging.getLogger(__name__)

__all__ = ["APP_HASH_LEN", "LearnedSchemaService", "NodeLearnedSet"]

#: ``app.hash``: the first 16 hex digits of the running bundle's SHA-256.
APP_HASH_LEN = 16
#: How many hashes and goals the service remembers the bundle of; a fleet runs a handful.
_MAX_RESOLVED = 256


@dataclass(frozen=True, slots=True)
class NodeLearnedSet:
    """A learned set of the bundle a node runs, with where it came from."""

    feature_set: FeatureSet
    app: str
    version: str
    bundle_sha: str
    schema_sha: str
    hints: Mapping[str, Any]


class LearnedSchemaService:
    def __init__(self, repo: LearnedSchemaRepoPort, compiled: CompiledSets) -> None:
        self._repo = repo
        self._compiled = compiled
        self._sets: dict[str, dict[int, LearnedSet]] = {}
        self._stored: dict[str, StoredBundle] = {}
        self._built: dict[bytes, FeatureSet] = {}
        # (hash or goal) -> the bundle it names; None is remembered too, so a
        # node on a bundle that teaches nothing costs one lookup, not one a poll.
        self._resolved: dict[tuple[str, ...], str | None] = {}

    def check_bundle(self, blob: bytes) -> None:
        """Raise LearnError, saying why, if an upload of *blob* must be refused.

        Its sets must be learnable, and it may not keep a second bundle of an
        application and version already kept with other sets: a node on trial
        names its bundle only by application and version, so the gateway could
        not tell which sets it runs.
        """
        learned = self._learn(blob)
        if not learned.sets:
            return
        header = learned.header
        mine = {s.key: s.sha for s in learned.sets}
        for sha in self._repo.bundles_for(header.app, header.version):
            if sha != header.sha256 and self._schema_shas(sha) != mine:
                raise LearnError(
                    f"{header.app} {header.version} is already known with other feature sets; "
                    "a changed set needs a new version"
                )

    def add_bundle(self, blob: bytes, origin: str) -> int:
        """Learn the bundle's sets; returns how many it teaches (0 if already kept or refused)."""
        try:
            learned = self._learn(blob)
        except LearnError as exc:
            log.warning("learned sets: nothing learned from %s: %s", origin, exc)
            return 0
        if not learned.sets:
            return 0
        header = learned.header
        schemas = [StoredSchema(s.sha, s.key, s.name, s.blob) for s in learned.sets]
        uploaded_at = clock.epoch()
        # Each form on its own: a bundle kept before signed forms were learned
        # gains its signed form when the library is read at the next start.
        kept = False
        for sha in dict.fromkeys((header.sha256, signed_form_sha256(blob))):
            if self._repo.has_bundle(sha):
                continue
            stored = StoredBundle(sha, header.app, header.version, header.pack, learned.spec, uploaded_at)
            kept = self._repo.add_bundle(stored, schemas) or kept
        if not kept:
            return 0
        self._resolved.clear()  # a hash or goal that named nothing may name this one
        log.info(
            "learned sets: %s teaches %s",
            origin,
            ", ".join(f"{s.name} (key {s.key})" for s in learned.sets),
        )
        return len(learned.sets)

    def _learn(self, blob: bytes) -> LearnedBundle:
        try:
            return learn_bundle(blob, self._compiled)
        except BundleError as exc:
            raise LearnError(str(exc)) from exc

    def _schema_shas(self, bundle_sha: str) -> dict[int, str]:
        return {row.set_key: row.schema_sha for row in self._repo.schemas_of(bundle_sha)}

    def sets_of(self, bundle_sha: str) -> dict[int, LearnedSet]:
        """The sets a kept bundle declares, by key, with their spec.cbor hints."""
        cached = self._sets.get(bundle_sha)
        if cached is not None:
            return cached
        stored = self._repo.bundle(bundle_sha)
        if stored is None:
            return {}
        self._stored[bundle_sha] = stored
        hints: Mapping[str, Any] = {}
        if stored.spec:
            spec = spec_v1.decode(stored.spec)  # checked by learn_bundle before it was kept
            hints = spec.get("sets", {})
        sets: dict[int, LearnedSet] = {}
        for row in self._repo.schemas_of(bundle_sha):
            s = parse_schema_v1(row.blob)
            sets[s.key] = LearnedSet(s.key, s.name, s.position, s.props, s.blob, dict(hints.get(s.name, {})))
        self._sets[bundle_sha] = sets
        return sets

    def running_bundle(self, app_state: Mapping[str, Any]) -> str | None:
        """The kept bundle a node runs, from its ``app`` set; None if no kept bundle is it."""
        if app_state.get("sta") == AppState.TRIAL:
            goal = app_state.get("set")
            parsed = parse_bundle_id(goal.lstrip("-")) if isinstance(goal, str) else None
            if parsed is None:
                return None
            return self._resolve(("goal", *parsed), lambda: self._repo.bundles_for(*parsed))
        h = app_state.get("hash")
        if not isinstance(h, str) or len(h) != APP_HASH_LEN:
            return None
        prefix = h.lower()
        return self._resolve(("hash", prefix), lambda: self._repo.bundles_with_prefix(prefix))

    def sets_for(self, app_state: Mapping[str, Any]) -> dict[int, LearnedSet]:
        """The learned sets of the bundle a node runs, by key, from its ``app`` set; empty if none."""
        bundle_sha = self.running_bundle(app_state)
        return self.sets_of(bundle_sha) if bundle_sha is not None else {}

    def _pick(self, found: list[str]) -> str | None:
        """One bundle of *found*: the newest, if all declare the same sets; else none (ambiguous)."""
        if len(found) <= 1:
            return found[0] if found else None
        if any(self._schema_shas(sha) != self._schema_shas(found[0]) for sha in found[1:]):
            return None
        stored = [b for b in (self._repo.bundle(sha) for sha in found) if b is not None]
        return max(stored, key=lambda b: b.uploaded_at).bundle_sha if stored else None

    def node_sets(self, app_state: Mapping[str, Any]) -> list[NodeLearnedSet]:
        """The learned sets of the bundle a node runs, as feature sets, with their origin and hints."""
        bundle_sha = self.running_bundle(app_state)
        if bundle_sha is None:
            return []
        sets = self.sets_of(bundle_sha)
        stored = self._stored.get(bundle_sha)
        if stored is None:
            return []
        return [
            NodeLearnedSet(as_feature_set(s, self._built), stored.app, stored.version, bundle_sha, s.sha, s.hints)
            for _, s in sorted(sets.items())
        ]

    def _resolve(self, key: tuple[str, ...], candidates: Callable[[], list[str]]) -> str | None:
        if key in self._resolved:
            return self._resolved[key]
        sha = self._pick(candidates())
        if len(self._resolved) >= _MAX_RESOLVED:
            self._resolved.clear()
        self._resolved[key] = sha
        return sha
