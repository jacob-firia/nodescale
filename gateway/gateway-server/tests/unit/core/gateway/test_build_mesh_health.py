# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the mesh health verdict rule.

The rule is pure, so every case is a hand-built input and a direct assertion —
no mesh service, no HTTP, no mocking.
"""

from __future__ import annotations

from typing import Any, get_args

import pytest

from src.core.gateway.rules.build_mesh_health import _TRIGGER_COPY, build_mesh_health
from src.core.gateway.use_cases.schemas.gateway_schemas import CoapContextStatus
from src.core.shared.device_noun import DEVICE_NOUN


def _ctx(**overrides: Any) -> CoapContextStatus:
    """A healthy CoAP context, with per-test overrides."""
    defaults: dict[str, Any] = {
        "reset_count": 0,
        "reset_count24h": 0,
        "last_reset_at": None,
        "last_reset_trigger": None,
        "reset_in_progress": False,
        "fget_payload_monitor": None,
        "reset_downtime_ms24h": 0,
    }
    defaults.update(overrides)
    return CoapContextStatus(**defaults)


def _health(**overrides: Any):
    """A healthy mesh, with per-test overrides."""
    defaults: dict[str, Any] = {
        "online_node_count": 50,
        "registered_node_count": 50,
        "expected_down_count": 0,
        "poll_success_rate_pct": 99.6,
        "poller_health": "ok",
        "no_route_to_mesh": False,
        "tx_wedge_active": False,
        "coap_context": _ctx(),
    }
    defaults.update(overrides)
    return build_mesh_health(**defaults)


class TestHealthyFleet:
    def test_all_reachable_is_ok_with_no_issues(self) -> None:
        vm = _health()
        assert vm.verdict == "ok"
        assert vm.issues == []
        assert vm.action is None
        assert "50" in vm.headline

    def test_healthy_needs_no_action(self) -> None:
        """A quiet card must not invent work for the operator."""
        vm = _health()
        assert vm.action is None
        assert vm.detail is None


class TestUnknown:
    def test_no_registered_nodes_is_unknown_not_down(self) -> None:
        """A gateway nobody has joined yet is not a failing gateway."""
        vm = _health(online_node_count=0, registered_node_count=0, coap_context=None)
        assert vm.verdict == "unknown"
        assert vm.issues == []


class TestExpectedDown:
    def test_expected_down_nodes_do_not_count_as_unreachable(self) -> None:
        """An OTA reboot is planned silence, not a fault."""
        vm = _health(online_node_count=48, registered_node_count=50, expected_down_count=2)
        assert vm.verdict == "ok"
        assert not any("unreachable" in i for i in vm.issues)

    def test_expected_down_is_still_reported(self) -> None:
        vm = _health(online_node_count=48, registered_node_count=50, expected_down_count=2)
        assert any("expected down" in i for i in vm.issues)

    def test_expected_down_leaves_the_denominator(self) -> None:
        """80 of 90 active devices is 89% -- yellow. Counting the ten planned
        reboots as active would make it 80 of 100, the same colour for a
        different, wrong reason; the unreachable count still excludes them."""
        vm = _health(online_node_count=80, registered_node_count=100, expected_down_count=10)
        assert vm.verdict == "fair"
        assert "10 of 100 devices unreachable" in vm.issues


class TestReachabilityTiers:
    """The badge grades the share of active devices answering with the fleet poll
    dot's cut-offs: above 90% green, above 60% yellow, the rest red."""

    def test_a_few_silent_devices_on_a_big_site_stay_green(self) -> None:
        """198 of 200 is 99%: green. Calling it degraded would read the same
        as 100 of 200."""
        vm = _health(online_node_count=198, registered_node_count=200)
        assert vm.verdict == "ok"
        assert vm.headline == "2 of 200 devices are not answering."
        assert "2 of 200 devices unreachable" in vm.issues

    def test_exactly_ninety_percent_is_yellow(self) -> None:
        """'Above 90%' is strict, matching the dot: 9 of 10 is not green."""
        vm = _health(online_node_count=9, registered_node_count=10)
        assert vm.verdict == "fair"

    def test_just_above_ninety_percent_is_green(self) -> None:
        vm = _health(online_node_count=91, registered_node_count=100)
        assert vm.verdict == "ok"

    def test_exactly_sixty_percent_is_red(self) -> None:
        vm = _health(online_node_count=6, registered_node_count=10)
        assert vm.verdict == "degraded"

    def test_just_above_sixty_percent_is_yellow(self) -> None:
        vm = _health(online_node_count=61, registered_node_count=100)
        assert vm.verdict == "fair"

    def test_partial_verdicts_carry_no_action_line(self) -> None:
        """The card itself links to Observability -- saying so is a restatement
        of the click the operator is already looking at. The issue list carries
        which devices and why."""
        for online in (80, 40):
            vm = _health(online_node_count=online, registered_node_count=100)
            assert vm.action is None
            assert vm.issues


class TestFaultsBelowTheThresholds:
    """Faults that do not reach 'unstable' or 'down' are listed, but only
    reachability colours the badge."""

    def test_low_poll_success_is_listed_but_does_not_colour_the_badge(self) -> None:
        vm = _health(poll_success_rate_pct=81.8)
        assert vm.verdict == "ok"
        assert "Poll success 81.8%" in vm.issues

    def test_poll_success_is_listed_at_the_green_cut_off(self) -> None:
        """The issue line appears exactly when the card's bar stops being
        green: 90% is not above 90%."""
        assert "Poll success 90.0%" in _health(poll_success_rate_pct=90.0).issues
        assert not any("Poll success" in i for i in _health(poll_success_rate_pct=90.1).issues)

    def test_missing_poll_success_does_not_invent_an_issue(self) -> None:
        vm = _health(poll_success_rate_pct=None)
        assert vm.verdict == "ok"
        assert vm.issues == []

    def test_one_reset_is_listed_but_stays_green(self) -> None:
        vm = _health(coap_context=_ctx(reset_count24h=1))
        assert vm.verdict == "ok"
        assert any("transport reset" in i for i in vm.issues)

    def test_a_stalling_mesh_is_listed_but_stays_green(self) -> None:
        vm = _health(stall_cycles=2)
        assert vm.verdict == "ok"
        assert any("Stalled 2 poll cycles" in i for i in vm.issues)


class TestUnstable:
    def test_three_resets_is_unstable(self) -> None:
        vm = _health(coap_context=_ctx(reset_count24h=3, last_reset_trigger="recvq_stall"))
        assert vm.verdict == "unstable"

    def test_reset_rate_is_spelled_out_not_left_as_a_bare_count(self) -> None:
        """25 resets/24h is one every ~58 min — the rate is the actionable form."""
        vm = _health(coap_context=_ctx(reset_count24h=25, last_reset_trigger="recvq_stall"))
        assert "58 min" in vm.headline

    def test_trigger_is_translated_out_of_firmware_vocabulary(self) -> None:
        vm = _health(coap_context=_ctx(reset_count24h=25, last_reset_trigger="recvq_stall"))
        assert vm.detail is not None
        assert "recvq_stall" not in vm.detail
        assert "socket reader" in vm.detail
        assert vm.action is not None
        assert "wsbrd" in vm.action

    def test_every_trigger_value_has_copy(self) -> None:
        """A trigger with no translation would print raw to an operator.

        Read from the schema rather than listed here, and checked against the
        copy table itself: a trigger missing from the table does not print raw,
        it silently borrows the "unrecorded reason" copy, which is a wrong
        sentence rather than an ugly one.
        """
        annotation = CoapContextStatus.model_fields["last_reset_trigger"].annotation
        (literal,) = (arg for arg in get_args(annotation) if arg is not type(None))
        triggers = get_args(literal)
        assert "recvq_growth" in triggers
        for trigger in triggers:
            assert trigger in _TRIGGER_COPY, trigger
            vm = _health(coap_context=_ctx(reset_count24h=5, last_reset_trigger=trigger))
            assert vm.detail is not None, trigger
            assert trigger not in vm.detail, trigger
            assert vm.action, trigger

    def test_measured_downtime_is_reported_when_present(self) -> None:
        vm = _health(
            coap_context=_ctx(reset_count24h=25, last_reset_trigger="recvq_stall", reset_downtime_ms24h=240_000)
        )
        assert vm.detail is not None
        assert "4 min" in vm.detail

    def test_no_downtime_claim_when_nothing_was_measured(self) -> None:
        """Never assert a cost the reset log did not actually record."""
        vm = _health(coap_context=_ctx(reset_count24h=25, last_reset_trigger="recvq_stall", reset_downtime_ms24h=0))
        assert vm.detail is not None
        assert "polling lost" not in vm.detail

    def test_reset_in_progress_is_unstable_and_needs_no_action(self) -> None:
        vm = _health(coap_context=_ctx(reset_in_progress=True))
        assert vm.verdict == "unstable"
        assert vm.action is None

    def test_no_route_to_the_mesh_outranks_everything(self) -> None:
        """No route beats a TX wedge and reset instability: nothing can answer."""
        vm = _health(
            no_route_to_mesh=True,
            tx_wedge_active=True,
            coap_context=_ctx(reset_count24h=5, last_reset_trigger="recvq_stall"),
        )
        assert vm.verdict == "down"
        assert "no route to the mesh" in vm.headline
        assert vm.action is not None
        assert "wsbrd" in vm.action
        assert vm.issues[0] == "No route to the mesh"

    def test_without_no_route_the_verdict_is_unchanged(self) -> None:
        vm = _health(no_route_to_mesh=False)
        assert vm.verdict == "ok"
        assert "No route to the mesh" not in vm.issues


class TestDown:
    def test_no_online_nodes_is_down(self) -> None:
        vm = _health(online_node_count=0, poller_health="down")
        assert vm.verdict == "down"
        assert vm.action is not None

    def test_poller_down_is_down_even_with_nodes_marked_online(self) -> None:
        vm = _health(poller_health="down")
        assert vm.verdict == "down"

    def test_a_just_restarted_gateway_is_not_an_outage(self) -> None:
        """Devices known from a previous run are in the registry from the
        moment the gateway boots, so nobody being online yet is the normal
        first poll cycle. Announcing "nothing is being monitored" on every
        startup teaches operators to ignore the card."""
        vm = _health(online_node_count=0, poller_health="unknown")
        assert vm.verdict != "down"

    def test_zero_online_is_still_down_once_the_poller_has_run(self) -> None:
        """The pre-poll exemption must not hide a real silent fleet."""
        vm = _health(online_node_count=0, poller_health="ok")
        assert vm.verdict == "down"


class TestTxWedge:
    def test_tx_wedge_outranks_reset_instability(self) -> None:
        """A wedge cannot be self-healed, so it must never read as 'unstable'."""
        vm = _health(tx_wedge_active=True, coap_context=_ctx(reset_count24h=25))
        assert vm.verdict == "down"

    def test_tx_wedge_names_the_operator_action(self) -> None:
        vm = _health(tx_wedge_active=True)
        assert vm.action is not None
        assert "wsbrd" in vm.action
        assert "will not clear" in vm.action


class TestRcpHealth:
    def test_rcp_fatals_are_surfaced_as_an_issue(self) -> None:
        vm = _health(rcp_fatal_count_24h=2)
        assert vm.verdict == "ok"
        assert any("Radio co-processor" in i for i in vm.issues)


class TestNoMeshService:
    def test_absent_coap_context_does_not_crash(self) -> None:
        vm = _health(coap_context=None)
        assert vm.verdict == "ok"


class TestDeviceNoun:
    """The sentences use the product's word for its devices: "devices", or a pack's."""

    def test_a_packs_noun_words_every_sentence_and_reset_restores_the_cores(self) -> None:
        DEVICE_NOUN.install({"field": "units"})
        try:
            vm = _health(online_node_count=198, registered_node_count=200)
            assert vm.headline == "2 of 200 units are not answering."
            assert "2 of 200 units unreachable" in vm.issues
            assert _health(online_node_count=5, registered_node_count=5).headline == "All 5 units reachable."
        finally:
            DEVICE_NOUN.reset()
        assert _health(online_node_count=5, registered_node_count=5).headline == "All 5 devices reachable."

    def test_two_packs_naming_a_noun_or_a_blank_one_are_refused(self) -> None:
        with pytest.raises(ValueError, match=r"\['a', 'b'\]"):
            DEVICE_NOUN.install({"a": "units", "b": "posts"})
        with pytest.raises(ValueError, match="blank"):
            DEVICE_NOUN.install({"a": "  "})
        assert DEVICE_NOUN.plural == "devices"
