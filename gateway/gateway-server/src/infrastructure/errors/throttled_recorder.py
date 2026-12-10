# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""At most one error record per key per interval, for a bounded number of keys.

A fault that repeats on every poll or every advertisement (a property that
never decodes, a node whose replies never ingest, a sender off every mesh)
would otherwise write one record each time and evict every other component's
records from the error store's ring. The caller asks :meth:`ThrottledRecorder.admit`
before recording; it answers yes for a key's first occurrence and then once
per interval.

The keys can come from the network (a sender's address), so the recorder
keeps at most ``max_keys`` of them and forgets the one recorded longest ago
when a new key would exceed that. A forgotten key is admitted again the next
time it occurs, so the cap can cost an extra record, never an unbounded table.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import TYPE_CHECKING, Generic, TypeVar

from src.core.shared.clock import monotonic

if TYPE_CHECKING:
    from collections.abc import Callable, Hashable

K = TypeVar("K", bound="Hashable")


class ThrottledRecorder(Generic[K]):
    """Admits one record per key per ``interval`` seconds, remembering at most ``max_keys`` keys."""

    def __init__(self, interval: float, max_keys: int, clock: Callable[[], float] = monotonic) -> None:
        if max_keys < 1:
            raise ValueError(f"max_keys must be at least 1, got {max_keys}")
        self._interval = interval
        self._max_keys = max_keys
        self._clock = clock
        # Oldest record first, so the key to forget at the cap is the first one.
        self._recorded_at: OrderedDict[K, float] = OrderedDict()

    def admit(self, key: K) -> bool:
        """Whether to record ``key`` now; a yes starts its next interval."""
        now = self._clock()
        last = self._recorded_at.get(key)
        if last is not None and now - last < self._interval:
            return False
        self._recorded_at[key] = now
        self._recorded_at.move_to_end(key)
        while len(self._recorded_at) > self._max_keys:
            self._recorded_at.popitem(last=False)
        return True

    def forget(self, key: K) -> None:
        """Drop ``key``, so its next occurrence is recorded at once."""
        self._recorded_at.pop(key, None)

    def __len__(self) -> int:
        return len(self._recorded_at)
