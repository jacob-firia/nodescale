# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Generic bounded ring buffer.

A fixed-capacity collection backed by collections.deque. When full, the oldest
item is evicted on append. Readers take a snapshot (``get_all``, ``query``,
``newest_while``); nothing waits on the buffer.
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Generic, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable

T = TypeVar("T")


class RingBuffer(Generic[T]):
    """Bounded in-memory ring buffer."""

    def __init__(self, capacity: int) -> None:
        self._buffer: deque[T] = deque(maxlen=capacity)

    def append(self, item: T) -> None:
        """Add an item. Evicts oldest if at capacity."""
        self._buffer.append(item)

    def get_all(self) -> list[T]:
        """Return all items in insertion order (oldest first)."""
        return list(self._buffer)

    def query(self, predicate: Callable[[T], bool]) -> list[T]:
        """Return items matching the predicate, in insertion order."""
        return [item for item in self._buffer if predicate(item)]

    def newest_while(self, predicate: Callable[[T], bool]) -> list[T]:
        """Return the longest run of newest items matching the predicate, oldest first.

        Walks back from the tail and stops at the first item that fails, so the
        cost is the length of the run, not of the buffer. Only equivalent to
        ``query`` when the predicate is monotonic in insertion order (every match
        is newer than every non-match), such as ``id > cursor`` over ascending ids.
        """
        run: list[T] = []
        for item in reversed(self._buffer):
            if not predicate(item):
                break
            run.append(item)
        run.reverse()
        return run

    def clear(self) -> None:
        """Remove all items."""
        self._buffer.clear()

    def __len__(self) -> int:
        return len(self._buffer)

    def peek_last(self) -> T:
        """Return the most-recently-appended item without removing it.

        Raises IndexError if the buffer is empty.
        """
        return self._buffer[-1]
