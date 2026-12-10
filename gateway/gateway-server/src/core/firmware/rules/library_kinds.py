# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The firmware-library kinds a pack registers beside the core's own.

The library holds the image targets' ``.gbl`` images and the application
bundles, and rolls them out. A pack whose devices fetch another image by name
(another chip's firmware, say) registers a :class:`LibraryKind` in
``PackRegistration.library_kinds``: the library then stores, lists, serves and
deletes that kind's files, ``<kind>-v<major>_<minor>.bin`` in the same TFTP
root, and no rollout ever targets them. The kind's ``fault`` checks each whole
upload, so a file the device would refuse never enters the library.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.core.firmware.rules.image_targets import rollout_processors

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

__all__ = ["LIBRARY_FILE_EXTENSION", "LIBRARY_KINDS", "LibraryKind", "LibraryKinds", "library_processors"]

#: The extension of every registered kind's files.
LIBRARY_FILE_EXTENSION = ".bin"

_KIND_NAME = re.compile(r"^[a-z][a-z0-9]*$")
_FILENAME = re.compile(r"^(?P<kind>[a-z][a-z0-9]*)-v(?P<major>\d+)_(?P<minor>\d+)\.bin$")


@dataclass(frozen=True)
class LibraryKind:
    """One kind of file a pack keeps in the firmware library.

    ``name`` is the kind as the library lists it (its "processor"): lower-case
    letters and digits, starting with a letter, and none of the core's kinds;
    the library refuses a kind without one. ``fault`` takes a whole uploaded
    file and returns why it is not an image of this kind, or None when it is;
    with no ``fault`` the library takes any file of the kind's name. Every
    field has a default, as every field of the pack contract does, so a field
    added later breaks no pack.
    """

    name: str = ""
    fault: Callable[[bytes], str | None] | None = None


class LibraryKinds:
    """The installed kinds, by name."""

    def __init__(self) -> None:
        self._by_name: dict[str, LibraryKind] = {}
        self._lock = threading.Lock()

    def install(self, kinds: Iterable[LibraryKind]) -> None:
        """Make these the registered kinds, replacing any installed before.

        Raises ``ValueError`` naming each kind that is malformed, one of the
        core's, or registered twice, and then leaves the installed ones as
        they were.
        """
        by_name: dict[str, LibraryKind] = {}
        bad: list[str] = []
        core = rollout_processors()
        for kind in kinds:
            if not _KIND_NAME.match(kind.name) or kind.name in core or kind.name in by_name:
                bad.append(kind.name)
            by_name[kind.name] = kind
        if bad:
            raise ValueError(
                f"library kind(s) {sorted(set(bad))}: each is [a-z][a-z0-9]*, registered once, "
                f"and none of the rollout kinds {core}"
            )
        with self._lock:
            self._by_name = by_name

    def reset(self) -> None:
        with self._lock:
            self._by_name = {}

    def names(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._by_name)

    def get(self, name: str) -> LibraryKind | None:
        with self._lock:
            return self._by_name.get(name)

    def parse(self, filename: str) -> tuple[LibraryKind, str] | None:
        """The registered kind a file name gives, with its version ("1.4"), or None."""
        match = _FILENAME.match(filename)
        kind = self.get(match.group("kind")) if match else None
        if match is None or kind is None:
            return None
        return kind, f"{match.group('major')}.{match.group('minor')}"

    @staticmethod
    def filename(name: str, version: str) -> str:
        """The file a kind's version is stored under: ``<kind>-v1_4.bin`` for "1.4"."""
        return f"{name}-v{version.replace('.', '_')}{LIBRARY_FILE_EXTENSION}"


#: The kinds of the product the process composed.
LIBRARY_KINDS = LibraryKinds()


def library_processors() -> list[str]:
    """Every kind the library holds: the rollout kinds, then each registered one."""
    return [*rollout_processors(), *LIBRARY_KINDS.names()]
