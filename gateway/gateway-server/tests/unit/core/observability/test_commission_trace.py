# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""build_commission_trace: chronological per-device timeline.

Consumes the OUTPUT DICTS of handle_device_events_ring (camelCase device
events) and handle_poll_trace (PollTracer rows: ts/type/node) — shapes
confirmed against diag_handlers._serialize_phase1_event and
poll_tracer.PollTracer.record_success/sample_failures.
"""

from src.core.observability.use_cases.diag_handlers import build_commission_trace


def _phase1_event(timestamp, event_kind, feature_set, value, message=None):
    return {
        "eventId": "x",
        "timestamp": timestamp,
        "deviceId": "AA:BB",
        "eventKind": event_kind,
        "featureSet": feature_set,
        "propertyName": None,
        "value": value,
        "previousValue": None,
        "sourceKind": "sync",
        "sourceSubsystem": "poll_observed",
        "sourceActor": None,
        "requestId": None,
        "outcome": "observed",
        "message": message,
    }


def test_merges_polls_events_and_force_reads_chronologically():
    device_events = {
        "deviceId": "AA:BB",
        "events": [
            _phase1_event("2026-06-10T10:00:07+00:00", "reported_change", "envsns", {"temp": 21.4}),
            _phase1_event(
                "2026-06-10T10:00:12+00:00",
                "force_read_returned",
                "envsns",
                {"temp": 21.6},
                message="latency_ms=140.0",
            ),
            _phase1_event("2026-06-10T10:00:02+00:00", "command_issued", "envsns", {"sample_interval": 30}),
        ],
        "count": 3,
    }
    poll_trace = {
        "events": [
            {"ts": "2026-06-10T10:00:11+00:00", "type": "success", "node": "AA:BB"},
            {"ts": "2026-06-10T10:00:06+00:00", "type": "success", "node": "AA:BB"},
            {"ts": "2026-06-10T10:00:01+00:00", "type": "success", "node": "AA:BB"},
        ],
        "count": 3,
    }
    trace = build_commission_trace("AA:BB", device_events, poll_trace)
    kinds = [row["kind"] for row in trace["timeline"]]
    assert kinds == ["poll", "write", "poll", "report", "poll", "force_read"]
    assert trace["summary"]["polls"] == 3
    assert trace["summary"]["reports"] == 1
    assert trace["summary"]["forceReads"] == 1
    # tick annotation: successful polls are numbered in chronological order
    poll_rows = [r for r in trace["timeline"] if r["kind"] == "poll"]
    assert poll_rows[1]["tick"] == 2


def test_other_nodes_polls_excluded_and_failures_carry_no_tick():
    poll_trace = {
        "events": [
            {"ts": "2026-06-10T10:00:03+00:00", "type": "success", "node": "AA:BB"},
            {
                "ts": "2026-06-10T10:00:02+00:00",
                "type": "failure",
                "node": "AA:BB",
                "new_failures": 1,
            },
            {"ts": "2026-06-10T10:00:01+00:00", "type": "success", "node": "CC:DD"},
        ],
    }
    trace = build_commission_trace("AA:BB", {"events": []}, poll_trace)
    assert len(trace["timeline"]) == 2  # CC:DD row excluded
    failure_row, success_row = trace["timeline"][0], trace["timeline"][1]
    assert failure_row["detail"]["success"] is False
    assert "tick" not in failure_row  # a failed poll is not a report tick
    assert success_row["tick"] == 1
    assert trace["summary"]["polls"] == 1


def test_empty_inputs_yield_empty_timeline():
    trace = build_commission_trace("AA:BB", {"events": []}, {"events": []})
    assert trace["timeline"] == []
    assert trace["summary"]["polls"] == 0


def test_error_payloads_from_composed_handlers_degrade_gracefully():
    # If a ring isn't initialized its handler returns {"error": ...} with no
    # "events" key — the merge must not raise.
    trace = build_commission_trace("AA:BB", {"error": "device_event_ring not initialized"}, {"error": "x"})
    assert trace["timeline"] == []
    assert trace["summary"]["polls"] == 0
