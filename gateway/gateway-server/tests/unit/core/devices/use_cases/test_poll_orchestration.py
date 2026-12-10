# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for poll orchestration function."""

import logging

import pytest

from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.use_cases.handlers import poll_orchestration
from src.core.devices.use_cases.handlers.poll_orchestration import get_handler_health, on_device_update
from src.infrastructure.store import NodeConfig, Store
from src.mesh.features_desc import NODE_SET


@pytest.fixture(autouse=True)
def _reset_failure_counts() -> None:
    """Clear module-level failure counts before each test for isolation."""
    poll_orchestration._handler_failure_counts.clear()


@pytest.mark.unit
class TestPollOrchestration:
    def _make_store(self) -> Store:
        store = Store()
        store.register(NodeConfig)
        return store

    def _make_success_result(self, device_id: str = "aa:bb:cc") -> PollResult:
        return PollResult(
            device_id=device_id,
            success=True,
            raw_data={
                NODE_SET: {"uptime": 100, "meshRssi": -45},
                "envsns": {"air_temp": 15.3, "humidity": 40.0},
            },
            reason=None,
            connectivity=ConnectivityInfo(
                status="online",
                poll_count=5,
                response_count=5,
                failed_polls=0,
                last_seen=1000.0,
                uri=None,
            ),
        )

    def test_handler_chain_is_called(self) -> None:
        """Handlers are called with store and result."""
        store = self._make_store()
        calls: list[tuple[Store, PollResult]] = []

        def handler(s: Store, r: PollResult) -> None:
            calls.append((s, r))

        result = self._make_success_result()
        on_device_update(store, result, [handler])

        assert len(calls) == 1
        assert calls[0][0] is store
        assert calls[0][1] is result

    def test_handler_exception_does_not_abort_chain(self) -> None:
        """A failing handler does not prevent subsequent handlers from running."""
        store = self._make_store()
        second_called = False

        def bad_handler(s: Store, r: PollResult) -> None:
            raise RuntimeError("boom")

        def good_handler(s: Store, r: PollResult) -> None:
            nonlocal second_called
            second_called = True

        on_device_update(store, self._make_success_result(), [bad_handler, good_handler])
        assert second_called

    def test_empty_handlers_list_is_no_op(self) -> None:
        """Empty handlers list runs without error; Store is not written."""
        store = self._make_store()
        on_device_update(store, self._make_success_result(), [])
        # Poll orchestration never writes to the Store — confirmed by no NodeConfig entries
        assert store.get_all(NodeConfig) == []

    def test_no_store_writes_on_success(self) -> None:
        """Successful poll does not write any records to Store."""
        store = self._make_store()
        on_device_update(store, self._make_success_result(), [])
        assert store.get_all(NodeConfig) == []

    def test_no_store_writes_on_failure(self) -> None:
        """Failed poll does not write any records to Store."""
        store = self._make_store()
        result = PollResult(
            device_id="aa:bb:cc",
            success=False,
            raw_data=None,
            reason="timeout",
            connectivity=ConnectivityInfo(
                status="offline",
                poll_count=5,
                response_count=2,
                failed_polls=3,
                last_seen=900.0,
                uri=None,
            ),
        )
        on_device_update(store, result, [])
        assert store.get_all(NodeConfig) == []

    def test_multiple_handlers_all_called(self) -> None:
        """All handlers in the chain are called in order."""
        store = self._make_store()
        order: list[int] = []

        def h1(s: Store, r: PollResult) -> None:
            order.append(1)

        def h2(s: Store, r: PollResult) -> None:
            order.append(2)

        on_device_update(store, self._make_success_result(), [h1, h2])
        assert order == [1, 2]

    def test_handler_success_resets_failure_count(self) -> None:
        """A successful handler invocation resets its failure count to 0."""
        store = self._make_store()
        call_count = 0

        def flaky_handler(s: Store, r: PollResult) -> None:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise RuntimeError("transient error")

        result = self._make_success_result()
        # Two failures
        on_device_update(store, result, [flaky_handler])
        on_device_update(store, result, [flaky_handler])
        assert poll_orchestration._handler_failure_counts.get("flaky_handler", 0) == 2

        # Success — count must be reset
        on_device_update(store, result, [flaky_handler])
        assert poll_orchestration._handler_failure_counts.get("flaky_handler", 0) == 0

    def test_handler_failure_increments_count(self) -> None:
        """Each consecutive failure increments the handler's failure count."""
        store = self._make_store()

        def bad_handler(s: Store, r: PollResult) -> None:
            raise RuntimeError("always fails")

        result = self._make_success_result()
        on_device_update(store, result, [bad_handler])
        assert poll_orchestration._handler_failure_counts["bad_handler"] == 1
        on_device_update(store, result, [bad_handler])
        assert poll_orchestration._handler_failure_counts["bad_handler"] == 2

    def test_warning_logged_after_3_failures(self, caplog: pytest.LogCaptureFixture) -> None:
        """A WARNING is emitted once the failure count reaches 3."""
        store = self._make_store()

        def bad_handler(s: Store, r: PollResult) -> None:
            raise RuntimeError("always fails")

        result = self._make_success_result()
        with caplog.at_level(logging.WARNING, logger="src.core.devices.use_cases.handlers.poll_orchestration"):
            for _ in range(3):
                on_device_update(store, result, [bad_handler])

        warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert warning_records, "Expected at least one WARNING log after 3 consecutive failures"
        assert "bad_handler" in warning_records[-1].message
        assert "3" in warning_records[-1].message

    def test_error_logged_after_10_failures(self, caplog: pytest.LogCaptureFixture) -> None:
        """An ERROR is emitted once the failure count reaches 10."""
        store = self._make_store()

        def bad_handler(s: Store, r: PollResult) -> None:
            raise RuntimeError("always fails")

        result = self._make_success_result()
        with caplog.at_level(logging.ERROR, logger="src.core.devices.use_cases.handlers.poll_orchestration"):
            for _ in range(10):
                on_device_update(store, result, [bad_handler])

        error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
        assert error_records, "Expected at least one ERROR log after 10 consecutive failures"
        assert "bad_handler" in error_records[-1].message
        assert "10" in error_records[-1].message

    def test_get_handler_health_returns_only_nonzero_entries(self) -> None:
        """get_handler_health() omits handlers with a zero failure count."""
        store = self._make_store()

        def bad_handler(s: Store, r: PollResult) -> None:
            raise RuntimeError("always fails")

        def good_handler(s: Store, r: PollResult) -> None:
            pass

        result = self._make_success_result()
        on_device_update(store, result, [bad_handler, good_handler])

        health = get_handler_health()
        assert "bad_handler" in health
        assert health["bad_handler"] == 1
        assert "good_handler" not in health

    def test_get_handler_health_returns_copy(self) -> None:
        """get_handler_health() returns a copy; mutations do not affect internal state."""
        store = self._make_store()

        def bad_handler(s: Store, r: PollResult) -> None:
            raise RuntimeError("always fails")

        on_device_update(store, self._make_success_result(), [bad_handler])
        health = get_handler_health()
        health["bad_handler"] = 999

        assert poll_orchestration._handler_failure_counts["bad_handler"] == 1
