# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the component health registry.

Errors are events; health is state. The registry is the state half: it answers
"what is broken right now", which the error ring deliberately cannot — a ring
of past events cannot distinguish a fault that recovered from one that did not.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import get_type_hints

import pytest

from src.core.shared.health import (
    DEGRADED,
    DOWN,
    OK,
    UNKNOWN,
    HealthRegistry,
)
from src.core.shared.ports import HealthReportingPort


class _StepClock:
    """A clock that advances one second per read, so `since` is comparable."""

    def __init__(self) -> None:
        self._t = 0

    def now(self) -> datetime:
        self._t += 1
        return datetime(2026, 1, 1, tzinfo=UTC).replace(microsecond=self._t)


class TestHealthReportingPort:
    """The port is the write-only contract every bounded context depends on."""

    def test_the_registry_satisfies_the_port(self) -> None:
        assert isinstance(HealthRegistry(), HealthReportingPort)

    def test_the_port_is_write_only(self) -> None:
        """A context that reports health has no business reading the roll-up."""
        assert not hasattr(HealthReportingPort, "rollup")
        assert not hasattr(HealthReportingPort, "snapshot")

    def test_the_port_takes_plain_types(self) -> None:
        """State is a plain str so no caller imports this module to name a level."""
        hints = get_type_hints(HealthReportingPort.report_health)
        assert hints["state"] is str
        assert hints["component"] is str


class TestReportingAComponent:
    def test_an_unreported_component_is_absent(self) -> None:
        assert HealthRegistry().snapshot() == {}

    def test_a_reported_component_appears_with_its_reason(self) -> None:
        reg = HealthRegistry()
        reg.report_health("feed.provider", DOWN, reason="auth_invalid")

        entry = reg.snapshot()["feed.provider"]
        assert entry.state == DOWN
        assert entry.reason == "auth_invalid"

    def test_an_unknown_state_string_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="BROKEN"):
            HealthRegistry().report_health("sensor.feed", "BROKEN")

    def test_reporting_the_same_state_does_not_move_since(self) -> None:
        """`since` answers "in this state since when", not "last heard from"."""
        reg = HealthRegistry(clock=_StepClock())
        reg.report_health("sensor.feed", OK)
        first = reg.snapshot()["sensor.feed"].since

        for _ in range(3):
            reg.report_health("sensor.feed", OK)

        assert reg.snapshot()["sensor.feed"].since == first

    def test_a_state_change_moves_since(self) -> None:
        reg = HealthRegistry(clock=_StepClock())
        reg.report_health("sensor.feed", OK)
        first = reg.snapshot()["sensor.feed"].since

        reg.report_health("sensor.feed", DOWN, reason="no_comms")

        assert reg.snapshot()["sensor.feed"].since > first

    def test_a_reason_change_alone_does_not_move_since(self) -> None:
        """The component has been down since it went down, not since the reason changed."""
        reg = HealthRegistry(clock=_StepClock())
        reg.report_health("feed.provider", DOWN, reason="no_comms")
        first = reg.snapshot()["feed.provider"].since

        reg.report_health("feed.provider", DOWN, reason="auth_invalid")

        entry = reg.snapshot()["feed.provider"]
        assert entry.since == first
        assert entry.reason == "auth_invalid"


class TestRollup:
    """Worst wins, and UNKNOWN never counts as bad news."""

    def test_an_empty_registry_rolls_up_unknown(self) -> None:
        """A gateway that has reported nothing is not healthy; it is unmeasured."""
        assert HealthRegistry().rollup() == UNKNOWN

    def test_all_ok_rolls_up_ok(self) -> None:
        reg = HealthRegistry()
        reg.report_health("sensor.feed", OK)
        reg.report_health("cloud-link", OK)

        assert reg.rollup() == OK

    def test_one_degraded_beats_ok(self) -> None:
        reg = HealthRegistry()
        reg.report_health("sensor.feed", OK)
        reg.report_health("feed.provider", DEGRADED, reason="no_comms")

        assert reg.rollup() == DEGRADED

    def test_one_down_beats_degraded(self) -> None:
        reg = HealthRegistry()
        reg.report_health("sensor.feed", DEGRADED)
        reg.report_health("feed.provider", DOWN)

        assert reg.rollup() == DOWN

    def test_unknown_is_excluded_from_the_rollup(self) -> None:
        """An unconfigured source must not read DOWN at boot.

        This is the property that makes the roll-up safe to alert on: a site
        with no provider key configured is not a site in trouble.
        """
        reg = HealthRegistry()
        reg.report_health("sensor.feed", OK)
        reg.report_health("feed.provider", UNKNOWN, reason="not_configured")

        assert reg.rollup() == OK

    def test_all_unknown_rolls_up_unknown(self) -> None:
        reg = HealthRegistry()
        reg.report_health("sensor.feed", UNKNOWN)
        reg.report_health("cloud-link", UNKNOWN)

        assert reg.rollup() == UNKNOWN


class TestPullSuppliers:
    """Some components expose counters, not a transition seam."""

    def test_a_supplier_is_read_at_snapshot_time(self) -> None:
        reg = HealthRegistry()
        state = [OK]
        reg.register_supplier("mesh.rcp", lambda: (state[0], None))

        assert reg.snapshot()["mesh.rcp"].state == OK
        state[0] = DOWN
        assert reg.snapshot()["mesh.rcp"].state == DOWN

    def test_a_supplier_counts_toward_the_rollup(self) -> None:
        reg = HealthRegistry()
        reg.report_health("sensor.feed", OK)
        reg.register_supplier("mesh.rcp", lambda: (DOWN, "inactive"))

        assert reg.rollup() == DOWN

    def test_a_supplier_transition_moves_since(self) -> None:
        reg = HealthRegistry(clock=_StepClock())
        state = [OK]
        reg.register_supplier("mesh.rcp", lambda: (state[0], None))
        first = reg.snapshot()["mesh.rcp"].since

        assert reg.snapshot()["mesh.rcp"].since == first  # steady state holds
        state[0] = DOWN
        assert reg.snapshot()["mesh.rcp"].since > first

    def test_a_raising_supplier_reads_unknown_not_down(self) -> None:
        """A probe that cannot answer has not proven anything is broken."""

        def boom() -> tuple[str, str | None]:
            raise RuntimeError("sidecar unreachable")

        reg = HealthRegistry()
        reg.register_supplier("cloud-link", boom)

        entry = reg.snapshot()["cloud-link"]
        assert entry.state == UNKNOWN
        assert entry.reason == "supplier_error"

    def test_a_raising_supplier_does_not_break_the_read(self) -> None:
        """One bad probe must not deny the operator every other component."""

        def boom() -> tuple[str, str | None]:
            raise RuntimeError("nope")

        reg = HealthRegistry()
        reg.report_health("sensor.feed", OK)
        reg.register_supplier("cloud-link", boom)

        assert reg.snapshot()["sensor.feed"].state == OK
        assert reg.rollup() == OK

    def test_a_supplier_returning_a_bad_state_reads_unknown(self) -> None:
        reg = HealthRegistry()
        reg.register_supplier("mesh.rcp", lambda: ("SIDEWAYS", None))

        assert reg.snapshot()["mesh.rcp"].state == UNKNOWN


class TestNonOkComponents:
    """The heartbeat carries the exceptions, never the whole table."""

    def test_only_non_ok_components_are_listed(self) -> None:
        reg = HealthRegistry()
        reg.report_health("sensor.feed", OK)
        reg.report_health("feed.provider", DOWN, reason="auth_invalid")
        reg.report_health("cloud-link", DEGRADED, reason="timeout")

        names = [c.component for c in reg.non_ok_components()]
        assert names == ["feed.provider", "cloud-link"]

    def test_unknown_components_are_not_listed(self) -> None:
        """UNKNOWN is excluded from the roll-up, so it is not an exception either."""
        reg = HealthRegistry()
        reg.report_health("feed.provider", UNKNOWN, reason="not_configured")

        assert reg.non_ok_components() == []

    def test_the_list_is_worst_first(self) -> None:
        reg = HealthRegistry()
        reg.report_health("cloud-link", DEGRADED)
        reg.report_health("feed.provider", DOWN)

        names = [c.component for c in reg.non_ok_components()]
        assert names == ["feed.provider", "cloud-link"]

    def test_the_list_can_be_capped(self) -> None:
        reg = HealthRegistry()
        for i in range(10):
            reg.report_health(f"c{i}", DOWN)

        assert len(reg.non_ok_components(limit=3)) == 3
