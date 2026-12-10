# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The firmware-library kinds a pack registers: their names, their files, and what refuses to install."""

from __future__ import annotations

import pytest

from src.core.firmware.rules.library_kinds import LIBRARY_KINDS, LibraryKind, LibraryKinds, library_processors

pytestmark = pytest.mark.unit

_BOARD = LibraryKind(name="board", fault=lambda image: None if image.startswith(b"BRD1") else "no BRD1")


def _installed(*kinds: LibraryKind) -> LibraryKinds:
    registry = LibraryKinds()
    registry.install(kinds)
    return registry


def test_a_registered_kind_s_file_name_gives_the_kind_and_version() -> None:
    registry = _installed(_BOARD)

    assert registry.parse("board-v1_4.bin") == (_BOARD, "1.4")
    assert registry.filename("board", "1.4") == "board-v1_4.bin"


@pytest.mark.parametrize("name", ["other-v1_4.bin", "board.bin", "board-v1_4.gbl", "Board-v1_4.bin", "board-v1.bin"])
def test_any_other_name_is_none_of_the_kinds(name: str) -> None:
    assert _installed(_BOARD).parse(name) is None


@pytest.mark.parametrize("name", ["main", "app", "Board", "2board", "bo-ard", ""])
def test_a_core_kind_or_a_malformed_name_refuses_to_install(name: str) -> None:
    registry = _installed(_BOARD)

    with pytest.raises(ValueError, match="library kind"):
        registry.install([LibraryKind(name=name, fault=_BOARD.fault)])
    # The refused install leaves the last good one in place.
    assert registry.names() == ("board",)


def test_a_kind_registered_twice_refuses_to_install() -> None:
    with pytest.raises(ValueError, match="board"):
        _installed(_BOARD, LibraryKind(name="board", fault=_BOARD.fault))


def test_the_library_lists_the_core_s_kinds_then_the_registered_ones() -> None:
    LIBRARY_KINDS.install([_BOARD])
    try:
        assert library_processors() == ["main", "coproc", "app", "board"]
    finally:
        LIBRARY_KINDS.reset()
    assert library_processors() == ["main", "coproc", "app"]
