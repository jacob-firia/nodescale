# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The pure halves of the poll acknowledgement protocol.

``build_poll_args`` and ``strip_report_seq`` are the whole wire contract with
no gateway attached, so the rules that are easy to get subtly wrong — the
null-vs-zero sentinel, `{}`-vs-null in slot 0, pruning a map the strip emptied
— are pinned here rather than inferred from a poll test.
"""

from __future__ import annotations

import pytest

from src.mesh.ack_protocol import build_poll_args, strip_report_seq
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


class TestBuildPollArgs:
    """The args are three elements, always, whatever is or isn't queued."""

    @pytest.mark.parametrize(
        ("desired", "targets", "ack"),
        [
            (None, None, None),
            ({}, {}, None),
            ({1: {5: True}}, None, None),
            (None, {4: [9]}, None),
            ({1: {5: True}}, {4: [9]}, 7),
            (None, None, 0),
        ],
    )
    def test_always_three_elements(self, desired: dict | None, targets: dict | None, ack: int | None) -> None:
        assert len(build_poll_args(desired, targets, ack)) == 3

    def test_empty_slots_are_maps_not_null(self) -> None:
        """Slot 0 null hard-fails the request on every firmware version.

        The firmware enters slot 0 as a map before it looks at anything else,
        so a null there is not "no desired properties" — it is a decode error
        that rejects the whole poll. Slot 1 is `{}` for symmetry and because
        the firmware treats a non-map there as "no targets" anyway.
        """
        args = build_poll_args(None, None, None)
        assert args[0] == {}
        assert args[1] == {}

    def test_absent_ack_is_none_not_zero(self) -> None:
        """The "nothing decoded yet" sentinel is null, and cannot be 0.

        0 is a real sequence value: a node reports it at boot and again on
        every 16-bit wrap. Sending 0 as a default would acknowledge a report
        that was never received, and the node would drop exactly the changes
        the acknowledgement exists to protect.
        """
        assert build_poll_args(None, None, None)[2] is None

    def test_zero_is_passed_through_as_a_real_ack(self) -> None:
        """The flip side: a genuine seq of 0 must survive as 0, not become null."""
        args = build_poll_args(None, None, 0)
        assert args[2] == 0
        assert args[2] is not None

    def test_payload_is_passed_through_unchanged(self) -> None:
        desired = {1: {5: True}}
        targets = {4: [9, 10]}
        args = build_poll_args(desired, targets, 42)
        assert args == [desired, targets, 42]


class TestStripReportSeq:
    """The sequence comes out, and an emptied map goes with it."""

    def test_extracts_seq_and_leaves_other_props(self) -> None:
        payload, seq = strip_report_seq({NODE_SET: {"reportSeq": 5, "uptime": 30}})
        assert seq == 5
        assert payload == {NODE_SET: {"uptime": 30}}

    def test_seq_only_payload_becomes_falsy(self) -> None:
        """The pruning half. Popping the key alone would leave `{"node": {}}`,
        which is truthy, so every idle poll would still read as an update."""
        payload, seq = strip_report_seq({NODE_SET: {"reportSeq": 5}})
        assert seq == 5
        assert payload == {}
        assert not payload

    def test_other_feature_sets_survive_a_pruned_node_set(self) -> None:
        payload, seq = strip_report_seq({NODE_SET: {"reportSeq": 5}, "pwr": {"batSoc": 91}})
        assert seq == 5
        assert payload == {"pwr": {"batSoc": 91}}

    def test_genuinely_empty_feature_set_is_not_pruned(self) -> None:
        """Only a map this function emptied is dropped.

        A feature set the node reported as empty carries information — it says
        the device runs that feature — and nothing here emptied it, so it stays.
        """
        payload, _ = strip_report_seq({NODE_SET: {"reportSeq": 5}, "tagctl": {}})
        assert payload == {"tagctl": {}}

    def test_absent_seq_returns_none_and_original_payload(self) -> None:
        original = {NODE_SET: {"uptime": 30}}
        payload, seq = strip_report_seq(original)
        assert seq is None
        assert payload == original

    def test_no_node_set_at_all(self) -> None:
        payload, seq = strip_report_seq({"pwr": {"batSoc": 91}})
        assert seq is None
        assert payload == {"pwr": {"batSoc": 91}}

    def test_empty_payload(self) -> None:
        assert strip_report_seq({}) == ({}, None)

    def test_seq_of_zero_is_a_real_sequence(self) -> None:
        """Boot and every wrap produce 0; it must not be confused with absent."""
        payload, seq = strip_report_seq({NODE_SET: {"reportSeq": 0}})
        assert seq == 0
        assert seq is not None
        assert payload == {}

    @pytest.mark.parametrize("bad", ["5", 5.0, None, [5], {"n": 5}, True, False])
    def test_non_integer_seq_is_treated_as_absent(self, bad: object) -> None:
        """A sequence we cannot trust is never acknowledged.

        Acking a garbled value would tell the node to release changes against a
        sequence it never sent. Dropping it costs one extra report; the node
        re-sends until something decodable comes back. `True` is included
        deliberately — it is an int in Python, and would otherwise ack seq 1.
        """
        payload, seq = strip_report_seq({NODE_SET: {"reportSeq": bad, "uptime": 30}})
        assert seq is None
        # Still stripped: a value we refuse to act on has no business reaching
        # the twin either.
        assert payload == {NODE_SET: {"uptime": 30}}

    def test_input_is_not_mutated(self) -> None:
        original = {NODE_SET: {"reportSeq": 5, "uptime": 30}}
        strip_report_seq(original)
        assert original == {NODE_SET: {"reportSeq": 5, "uptime": 30}}

    def test_key_order_is_preserved(self) -> None:
        """node keeps its position rather than being dropped and re-appended."""
        payload, _ = strip_report_seq(
            {"pwr": {"batSoc": 91}, NODE_SET: {"reportSeq": 5, "uptime": 30}, "envsns": {"air_temp": 1.0}}
        )
        assert list(payload) == ["pwr", NODE_SET, "envsns"]
