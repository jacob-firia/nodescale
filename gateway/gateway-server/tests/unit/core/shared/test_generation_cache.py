# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The settings memo must be fast, correct after a write, and bounded when stale."""

from src.core.shared.generation_cache import GenerationCache


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class Loader:
    """Counts loads so a test can assert the database was not touched."""

    def __init__(self, value: object = "row-1") -> None:
        self.value = value
        self.calls = 0

    def __call__(self) -> object:
        self.calls += 1
        return self.value


class TestItAvoidsTheRepeatedRead:
    def test_the_second_read_does_not_call_the_loader(self) -> None:
        cache: GenerationCache[object] = GenerationCache(max_age_s=30.0, monotonic=FakeClock())
        loader = Loader()

        assert cache.get(loader) == "row-1"
        assert cache.get(loader) == "row-1"

        assert loader.calls == 1

    def test_a_burst_of_reads_costs_one_load(self) -> None:
        """The shape that motivated this: one read per node, per poll cycle."""
        cache: GenerationCache[object] = GenerationCache(max_age_s=30.0, monotonic=FakeClock())
        loader = Loader()

        for _ in range(97):
            cache.get(loader)

        assert loader.calls == 1
        assert cache.stats()["hits"] == 96


class TestAWriteIsVisibleImmediately:
    def test_invalidate_forces_the_next_read_to_reload(self) -> None:
        cache: GenerationCache[object] = GenerationCache(max_age_s=30.0, monotonic=FakeClock())
        loader = Loader(value="before")
        assert cache.get(loader) == "before"

        cache.invalidate()
        loader.value = "after"

        assert cache.get(loader) == "after"
        assert loader.calls == 2

    def test_an_operator_edit_does_not_wait_for_the_clock(self) -> None:
        """A settings write must not appear ignored for the length of the TTL."""
        clock = FakeClock()
        cache: GenerationCache[object] = GenerationCache(max_age_s=3600.0, monotonic=clock)
        loader = Loader(value="off")
        cache.get(loader)

        cache.invalidate()
        loader.value = "on"

        assert cache.get(loader) == "on"


class TestStalenessIsBounded:
    def test_the_value_is_reloaded_once_the_max_age_passes(self) -> None:
        clock = FakeClock()
        cache: GenerationCache[object] = GenerationCache(max_age_s=30.0, monotonic=clock)
        loader = Loader(value="old")
        cache.get(loader)

        clock.advance(31.0)
        loader.value = "new"

        assert cache.get(loader) == "new"
        assert loader.calls == 2

    def test_the_value_is_held_right_up_to_the_max_age(self) -> None:
        clock = FakeClock()
        cache: GenerationCache[object] = GenerationCache(max_age_s=30.0, monotonic=clock)
        loader = Loader()
        cache.get(loader)

        clock.advance(29.9)
        cache.get(loader)

        assert loader.calls == 1


class TestItReportsWhatItDid:
    def test_stats_distinguish_hits_from_misses(self) -> None:
        cache: GenerationCache[object] = GenerationCache(max_age_s=30.0, monotonic=FakeClock())
        loader = Loader()

        cache.get(loader)
        cache.get(loader)
        cache.invalidate()
        cache.get(loader)

        stats = cache.stats()
        assert stats["misses"] == 2
        assert stats["hits"] == 1
