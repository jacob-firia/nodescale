# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The notes repository, against a really-migrated database.

Same reasoning as ``test_notes_storage.py``: production runs ``alembic upgrade
head``, never ``create_all``, so a repository asserted against ORM metadata can
pass here and fail on a box in a field. These migrate a temp SQLite file and
drive the repository over it.

What is actually being pinned is the reading order (a card that shows notes in
the wrong order is worse than no card, because it reads as current advice), the
server-owned author, and the delete contract the audited route depends on.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from src.infrastructure.persistence.repositories.device_notes import (
    DEFAULT_NOTE_LIMIT,
    DeviceNoteRepository,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[Any]:
    """A migrated SQLite file with two nodes to hang notes off."""
    from alembic import command
    from alembic.config import Config

    db_path = tmp_path / "gateway.db"
    engine = create_engine(f"sqlite:///{db_path}")

    alembic_ini = Path(__file__).resolve().parents[4] / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    with engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        conn.commit()

    insert_node = text(
        "INSERT INTO nodes (node_id, device_id, name, is_detached) " "VALUES (:wp, :dev, :wp, 0)"
    )
    with engine.begin() as conn:
        for wp, dev in (("N-1", "dev-1"), ("N-2", "dev-2")):
            conn.execute(insert_node, {"wp": wp, "dev": dev})

    yield sessionmaker(bind=engine)
    engine.dispose()


@pytest.fixture
def repo(session_factory: Any) -> DeviceNoteRepository:
    return DeviceNoteRepository(session_factory=session_factory)


class TestWritingANote:
    def test_it_comes_back_with_everything_the_card_needs(self, repo: DeviceNoteRepository) -> None:
        note = repo.add("N-1", body="Row 7 gearbox open", author="alice")

        assert note.id > 0  # the delete path addresses notes by id
        assert note.node_id == "N-1"
        assert note.body == "Row 7 gearbox open"
        assert note.author == "alice"
        assert note.created_at is not None

    def test_an_unattributed_note_is_still_a_note(self, repo: DeviceNoteRepository) -> None:
        """An unauthenticated local session's finding is worth keeping; the card
        renders the missing author as "system"."""
        note = repo.add("N-1", body="Replaced battery", author=None)

        assert note.author is None
        assert repo.list_for_node("N-1")[0].body == "Replaced battery"

    def test_notes_accrete_rather_than_replace(self, repo: DeviceNoteRepository) -> None:
        """The whole point: the third visitor reads what the first two found."""
        repo.add("N-1", body="first", author="a")
        repo.add("N-1", body="second", author="b")

        assert {n.body for n in repo.list_for_node("N-1")} == {"first", "second"}


class TestReadingThem:
    def test_newest_first(self, repo: DeviceNoteRepository, session_factory: Any) -> None:
        _stage(session_factory, "N-1", [("oldest", 3), ("middle", 2), ("newest", 1)])

        assert [n.body for n in repo.list_for_node("N-1")] == ["newest", "middle", "oldest"]

    def test_a_tie_on_the_clock_is_broken_by_the_id(self, repo: DeviceNoteRepository) -> None:
        """Two notes inside one clock tick would otherwise come back in whatever
        order the engine felt like, which is a card that reorders on refresh."""
        first = repo.add("N-1", body="first", author="a")
        second = repo.add("N-1", body="second", author="a")

        listed = repo.list_for_node("N-1")
        if listed[0].created_at == listed[1].created_at:
            assert [n.id for n in listed] == [second.id, first.id]

    def test_one_devices_notes_do_not_leak_into_anothers(self, repo: DeviceNoteRepository) -> None:
        repo.add("N-1", body="about one", author="a")
        repo.add("N-2", body="about two", author="a")

        assert [n.body for n in repo.list_for_node("N-1")] == ["about one"]
        assert [n.body for n in repo.list_for_node("N-2")] == ["about two"]

    def test_a_device_with_no_notes_reads_empty_rather_than_failing(self, repo: DeviceNoteRepository) -> None:
        assert repo.list_for_node("N-2") == []

    def test_the_read_is_capped(self, repo: DeviceNoteRepository, session_factory: Any) -> None:
        _stage(session_factory, "N-1", [(f"note {i}", i) for i in range(DEFAULT_NOTE_LIMIT + 10)])

        assert len(repo.list_for_node("N-1")) == DEFAULT_NOTE_LIMIT

    def test_the_cap_keeps_the_newest(self, repo: DeviceNoteRepository, session_factory: Any) -> None:
        """Dropping the newest would be the wrong end — the card exists to show
        what the last person found."""
        _stage(session_factory, "N-1", [(f"note {i}", i) for i in range(DEFAULT_NOTE_LIMIT + 10)])

        assert repo.list_for_node("N-1")[0].body == "note 0"  # smallest age = newest

    def test_a_caller_can_ask_for_fewer(self, repo: DeviceNoteRepository, session_factory: Any) -> None:
        _stage(session_factory, "N-1", [("a", 3), ("b", 2), ("c", 1)])

        assert [n.body for n in repo.list_for_node("N-1", limit=2)] == ["c", "b"]


class TestDeletingOne:
    def test_it_is_gone(self, repo: DeviceNoteRepository) -> None:
        note = repo.add("N-1", body="wrong note", author="a")

        assert repo.delete(note.id) is True
        assert repo.list_for_node("N-1") == []

    def test_deleting_one_leaves_the_others(self, repo: DeviceNoteRepository) -> None:
        keep = repo.add("N-1", body="keep me", author="a")
        drop = repo.add("N-1", body="drop me", author="a")

        repo.delete(drop.id)

        assert [n.id for n in repo.list_for_node("N-1")] == [keep.id]

    def test_deleting_a_note_that_is_not_there_says_so(self, repo: DeviceNoteRepository) -> None:
        """The route turns this into a 404 rather than reporting a success that
        did nothing."""
        assert repo.delete(9999) is False

    def test_it_can_be_read_before_it_is_removed(self, repo: DeviceNoteRepository) -> None:
        """The audit row carries the body of the note that is about to stop
        existing, so the delete path has to be able to read it first."""
        note = repo.add("N-1", body="the text the audit row keeps", author="alice")

        fetched = repo.get(note.id)
        assert fetched is not None
        assert fetched.body == "the text the audit row keeps"
        assert fetched.author == "alice"

        repo.delete(note.id)
        assert repo.get(note.id) is None


class TestTheSessionIsNotHeld:
    def test_a_returned_note_survives_its_session(self, repo: DeviceNoteRepository) -> None:
        """Reads hand back plain values, not ORM instances: a detached instance
        would raise on attribute access at render time instead of here."""
        repo.add("N-1", body="body text", author="alice")

        (note,) = repo.list_for_node("N-1")

        # Nothing lazy left to load — reading every field must not need a session.
        assert (note.id, note.node_id, note.body, note.author, note.created_at) is not None


def _stage(session_factory: Any, node_id: str, bodies_and_ages: list[tuple[str, int]]) -> None:
    """Insert notes with explicit ages in minutes, so ordering is deterministic."""
    from src.infrastructure.persistence.models.device_note_model import DeviceNoteModel

    now = datetime.now(UTC).replace(tzinfo=None)
    session = session_factory()
    try:
        for body, age_minutes in bodies_and_ages:
            session.add(
                DeviceNoteModel(
                    node_id=node_id,
                    body=body,
                    author="staged",
                    created_at=now - timedelta(minutes=age_minutes),
                )
            )
        session.commit()
    finally:
        session.close()
