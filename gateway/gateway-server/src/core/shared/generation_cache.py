# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A process-wide memo for values read constantly and written rarely.

Several settings reads sit directly on hot paths. The view-model-cache flag is
consulted once per poll reply and on several read routes; a pack's settings
row may be read by every gateway-context build. Both are backed by SQLite, both
answer the same way for hours at a time, and on a site of about 100 nodes the flag alone
costs on the order of a hundred synchronous database reads per poll cycle — on
a single-threaded event loop, for a value that changes when an operator edits a
form.

The cache has to be process-wide rather than per-instance because the services
that read these values are request-scoped: a new one is constructed per
request, so anything it remembered would die with it.

## Why a generation counter and a TTL, rather than either alone

Writers bump the generation, which makes an edit visible on the very next read
— correctness does not depend on waiting for a clock. The TTL then bounds
staleness for the writes the generation cannot see: another process holding its
own copy of this cache, or a direct edit to the database file. Without the
generation an operator's change would appear to be ignored for the length of
the TTL; without the TTL an out-of-band write would be missed until restart.

Staleness is therefore bounded in the type system — the max age is a
constructor argument, not a comment — which is the same discipline the fleet
read models use for the inputs their triggers cannot cover.
"""

import threading
import time
from collections.abc import Callable
from typing import Generic, Optional, TypeVar

T = TypeVar("T")


class GenerationCache(Generic[T]):
    """One cached value, invalidated by writers and bounded by a max age.

    Thread-safe: the gateway serves requests on an event loop but does its
    mesh work on threads, and both read these settings.
    """

    def __init__(self, *, max_age_s: float, monotonic: Callable[[], float] = time.monotonic) -> None:
        """
        Args:
            max_age_s: How long a cached value may be served without a
                re-read, in the absence of any invalidation.
            monotonic: Clock source, injectable so tests can age the cache
                without sleeping.
        """
        self._max_age_s = max_age_s
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._value: Optional[T] = None
        self._loaded_at = 0.0
        self._generation = 0
        self._loaded_generation = -1
        self._hits = 0
        self._misses = 0

    def get(self, compute: Callable[[], T]) -> T:
        """Return the cached value, calling ``compute`` only on a miss.

        ``compute`` runs outside the lock is *not* attempted here: these loads
        are short database reads, and letting two threads race one would defeat
        the point of the cache on exactly the burst it exists to absorb.
        """
        with self._lock:
            now = self._monotonic()
            fresh = (
                self._loaded_generation == self._generation
                and self._value is not None
                and (now - self._loaded_at) < self._max_age_s
            )
            if fresh:
                self._hits += 1
                return self._value  # type: ignore[return-value]
            value = compute()
            self._value = value
            self._loaded_at = now
            self._loaded_generation = self._generation
            self._misses += 1
            return value

    def invalidate(self) -> None:
        """Discard the cached value; the next read re-loads it.

        Called by writers. Bumping a counter rather than clearing the slot
        keeps this safe against a load that is in flight: that load records the
        generation it started from, so it cannot install a value that predates
        this write.
        """
        with self._lock:
            self._generation += 1

    def stats(self) -> dict[str, int]:
        """Hit/miss counts, for asserting the cache is actually being used."""
        with self._lock:
            return {"hits": self._hits, "misses": self._misses, "generation": self._generation}
