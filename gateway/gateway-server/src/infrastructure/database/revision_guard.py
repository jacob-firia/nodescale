# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What startup reports around Alembic's ``upgrade head``.

An older gateway-server image started on a database that a newer image has
already migrated finds a revision it does not ship. Alembic then fails with
"Can't locate revision" deep inside ``upgrade``, the container restarts,
fails again, and the log shows only an Alembic stack trace. Migrations are
forward-only, so nothing this image can do makes that database usable: the
way back is the backup taken before the newer image migrated it (the deploy
script keeps one per gateway-server deploy). So the check runs before
``upgrade``, records a typed error the cloud can count, and stops with a
message that names the cause.

The second report is for the partial-migration recovery in ``_run_migrations``:
it repairs the schema and stamps the database at head, which marks every
migration after the one that failed as applied without running it. A data
migration among them never runs. That recovery stays as it is; this records
that it happened, and from which revision, so it is never silent.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from src.core.observability.error_record import ErrorRecord
from src.core.observability.severity import Severity
from src.infrastructure.errors.error_store import get_error_store
from src.infrastructure.logging.ring_emitters import ErrorStoreEmitter

if TYPE_CHECKING:
    from collections.abc import Iterable

    from alembic.script import ScriptDirectory

DATABASE_REVISION_UNKNOWN = "database.revision_unknown"
DATABASE_PARTIAL_MIGRATION_STAMPED = "database.partial_migration_stamped"

_COMPONENT = "database"


class DatabaseRevisionUnknownError(RuntimeError):
    """The database is at an Alembic revision this image does not ship."""


def unknown_revisions(current: Iterable[str], script: ScriptDirectory) -> list[str]:
    """The revisions in ``current`` that ``script`` has no migration for.

    Compared by exact id: ``ScriptDirectory.get_revision`` also accepts a
    unique prefix, which would let a truncated id pass as known.
    """
    known = {rev.revision for rev in script.walk_revisions()}
    return sorted(rev for rev in current if rev not in known)


def check_database_revision(current: Iterable[str], script: ScriptDirectory) -> None:
    """Raise ``DatabaseRevisionUnknownError`` if the database is past this image.

    ``current`` is the database's revisions (``alembic_version``); an empty
    one (a new database) always passes.
    """
    current = tuple(current)
    unknown = unknown_revisions(current, script)
    if not unknown:
        return
    heads = sorted(script.get_heads())
    message = (
        f"The database is at Alembic revision {', '.join(unknown)}, which this gateway-server "
        f"image does not have (its newest is {', '.join(heads)}). Either a newer image migrated "
        "this database, or its revisions are on a line this image's migrations do not continue "
        "(they start from a baseline of their own). Migrations only go forward, so this image "
        "cannot use it. After a newer image: restore the database backup taken before that "
        "upgrade (the deploy that moved this gateway away from this image keeps one as db.bak), "
        "or run an image that has this revision. On another line: first run a release whose "
        "migrations hold both lines. Not starting, and not changing the database."
    )
    _report(
        ErrorRecord(
            timestamp=time.time(),
            error_code=DATABASE_REVISION_UNKNOWN,
            severity=Severity.CRITICAL,
            component=_COMPONENT,
            message=message,
            context={"database_revisions": list(current), "unknown": unknown, "image_heads": heads},
        )
    )
    raise DatabaseRevisionUnknownError(message)


def report_partial_migration_stamped(from_revisions: Iterable[str], head: str | None, error: str) -> None:
    """Record that a revision that failed after the schema repair was stamped, not run."""
    from_revisions = list(from_revisions)
    _report(
        ErrorRecord(
            timestamp=time.time(),
            error_code=DATABASE_PARTIAL_MIGRATION_STAMPED,
            severity=Severity.HIGH,
            component=_COMPONENT,
            message=(
                f"An upgrade from {', '.join(from_revisions) or 'an empty version table'} failed "
                f"({error[:200]}). The schema was repaired and revision {head} stamped: it is "
                "marked applied but did not run, so any data change it makes is missing; the "
                "revisions after it ran."
            ),
            context={"from_revisions": from_revisions, "stamped_at": head},
        )
    )


def _report(record: ErrorRecord) -> None:
    # Migrations run before the ErrorStore exists, so the record usually goes
    # straight to the emitter the store would have handed it to: the same
    # `error.<code>` log line, through the same channel.
    store: Any = get_error_store()
    if store is not None:
        store.record(record)
    else:
        ErrorStoreEmitter().on_error_recorded(record)
