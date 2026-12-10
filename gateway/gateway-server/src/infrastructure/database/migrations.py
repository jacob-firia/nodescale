# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Where the gateway's migrations live, and which heads it brings a database to.

The core's revisions are one chain in ``alembic/versions``. A pack whose tables
need migrations of its own keeps them in a folder of its own (its
``PackRegistration.migrations``): one Alembic branch, labelled with the pack's
id, rooted on the core's head when the branch began. A database then holds one
row per branch, so the runner upgrades to ``heads``, never ``head``.

A product that stops composing a pack keeps that pack's folder as *retired*: its
revisions stay known, so a database a gateway migrated while it ran the pack
still boots (the revision guard refuses a revision it does not know), but the
runner no longer upgrades that branch, and a new database never gets its tables.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from alembic.config import Config

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from alembic.script import ScriptDirectory

GATEWAY_ROOT = Path(__file__).resolve().parents[3]
ALEMBIC_INI = GATEWAY_ROOT / "alembic.ini"
#: The core's revisions.
CORE_VERSIONS = GATEWAY_ROOT / "alembic" / "versions"


def pack_migration_dirs(packs: Iterable[Any]) -> list[Path]:
    """The migration folders of ``packs`` that declare one, in pack order."""
    return [Path(pack.migrations).resolve() for pack in packs if getattr(pack, "migrations", None)]


def migration_config(packs: Iterable[Any] = (), retired: Iterable[Path | str] = ()) -> Config:
    """An Alembic config over the core's revisions, each composed pack's, and each retired pack's."""
    locations = list(dict.fromkeys([CORE_VERSIONS.resolve(), *pack_migration_dirs(packs), *map(_dir, retired)]))
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("path_separator", "os")
    cfg.set_main_option("version_locations", os.pathsep.join(str(p) for p in locations))
    return cfg


def upgrade_targets(script: ScriptDirectory, packs: Iterable[Any] = ()) -> str | list[str]:
    """What to upgrade or stamp to: ``"heads"``, or the composed branches' newest revisions.

    Each composed folder (the core's, each composed pack's) contributes its own newest
    revisions, those no later revision in the same folder follows; a target another
    target descends from is dropped. With no retired folder that is every head, and the
    target is the plain ``"heads"``. A retired branch's revisions are never a target,
    even when it is the newest thing past the core's head.
    """
    composed = [CORE_VERSIONS.resolve(), *pack_migration_dirs(packs)]
    by_dir: dict[Path, set[str]] = {}
    for rev in script.walk_revisions():
        folder = _revision_dir(script, rev.revision)
        root = next((c for c in composed if _in_any(folder, [c])), None)
        if root is not None:
            by_dir.setdefault(root, set()).add(rev.revision)
    newest = {
        rev for revs in by_dir.values() for rev in revs if not any(child in revs for child in _children(script, rev))
    }
    ancestors = {a for t in newest for a in _ancestors(script, t)}
    kept = sorted(newest - ancestors)
    return "heads" if kept == sorted(script.get_heads()) else kept


def target_heads(script: ScriptDirectory, targets: str | Sequence[str]) -> list[str]:
    """The revision ids ``targets`` stands for."""
    return sorted(script.get_heads()) if targets == "heads" else list(targets)


def pending_revisions(script: ScriptDirectory, current: Sequence[str], targets: str | Sequence[str]) -> list[str]:
    """The revisions an upgrade from ``current`` to ``targets`` applies, each after those it follows."""
    applied = {rev.revision for head in current for rev in script.iterate_revisions(head, "base")}
    order: list[str] = []
    for target in target_heads(script, targets):
        for rev in reversed(list(script.iterate_revisions(target, "base"))):
            if rev.revision not in applied and rev.revision not in order:
                order.append(rev.revision)
    return order


def _children(script: ScriptDirectory, revision: str) -> frozenset[str]:
    rev = script.get_revision(revision)
    return frozenset(rev.nextrev) if rev is not None else frozenset()


def _ancestors(script: ScriptDirectory, revision: str) -> set[str]:
    """Every revision ``revision`` descends from, itself excluded."""
    return {rev.revision for rev in script.iterate_revisions(revision, "base")} - {revision}


def _dir(path: Path | str) -> Path:
    return Path(path).resolve()


def _revision_dir(script: ScriptDirectory, revision: str) -> Path:
    rev = script.get_revision(revision)
    if rev is None or rev.path is None:
        msg = f"revision {revision} has no file"
        raise LookupError(msg)
    return Path(rev.path).resolve().parent


def _in_any(folder: Path, roots: Iterable[Path]) -> bool:
    return any(folder == root or folder.is_relative_to(root) for root in roots)
