# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The view-model-cache flag must not cost a database read per poll reply.

This flag guards both the read routes and the ingest handlers, so it is
consulted once per device on every poll cycle — on the order of a hundred
synchronous SQLite reads per cycle on a real site, on the event loop, for a
value an operator changes approximately never.
"""

import pytest

from src.core.gateway.use_cases.services.gateway_settings_service import (
    GatewaySettingsService,
    view_model_flag_cache,
)


class Row:
    def __init__(self, enabled: bool = True) -> None:
        self.view_model_cache_enabled = enabled


class CountingSession:
    """A stand-in Session that records how many queries it was asked for."""

    def __init__(self, row: Row) -> None:
        self._row = row
        self.queries = 0
        self.commits = 0

    def query(self, _model: object) -> "CountingSession":
        self.queries += 1
        return self

    def first(self) -> Row:
        return self._row

    def commit(self) -> None:
        self.commits += 1


@pytest.fixture(autouse=True)
def _clean_cache():
    """The cache is process-wide by design, so each test starts from empty."""
    view_model_flag_cache().invalidate()
    yield
    view_model_flag_cache().invalidate()


class TestTheFlagIsReadOnce:
    def test_a_second_read_does_not_query_the_database(self) -> None:
        session = CountingSession(Row(enabled=True))
        service = GatewaySettingsService(session)

        assert service.get_view_model_cache_enabled() is True
        assert service.get_view_model_cache_enabled() is True

        assert session.queries == 1

    def test_a_poll_cycles_worth_of_reads_costs_one_query(self) -> None:
        """Each reader builds its own service — the cache cannot live on one."""
        row = Row(enabled=True)
        sessions = [CountingSession(row) for _ in range(97)]

        for session in sessions:
            GatewaySettingsService(session).get_view_model_cache_enabled()

        assert sum(s.queries for s in sessions) == 1


class TestAWriteIsVisibleAtOnce:
    def test_setting_the_flag_is_reflected_by_the_next_read(self) -> None:
        row = Row(enabled=True)
        session = CountingSession(row)
        service = GatewaySettingsService(session)
        assert service.get_view_model_cache_enabled() is True

        service.set_view_model_cache_enabled(enabled=False)

        assert service.get_view_model_cache_enabled() is False

    def test_a_write_through_one_service_is_seen_by_another(self) -> None:
        """Services are request-scoped, so the writer is never the reader."""
        row = Row(enabled=True)
        GatewaySettingsService(CountingSession(row)).get_view_model_cache_enabled()

        GatewaySettingsService(CountingSession(row)).set_view_model_cache_enabled(enabled=False)

        assert GatewaySettingsService(CountingSession(row)).get_view_model_cache_enabled() is False
