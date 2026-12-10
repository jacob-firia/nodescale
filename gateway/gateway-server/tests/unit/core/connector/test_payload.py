# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The connector payload: its committed JSON Schema, its golden vectors, and its experimental mark."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.core.connector import payload
from src.core.connector.payload import ConnectorBatch, make_batch, make_event

SCHEMA_FILE = Path(payload.__file__).with_name("connector-payload.schema.json")
VECTORS = Path(__file__).with_name("vectors")

GATEWAY = {"id": "0123456789abcdef0123456789abcdef", "name": "North field", "product": "demo", "version": "1.4.0"}
SESSION = "5f0c6a1e9b2d4c7e8a1f3b5d7c9e0a2b"
ALARM = {
    "uuid": "7d1f8f2a-5b0e-4c3a-9f1e-2b6d8c4a1e3f",
    "node_id": "node-0007",
    "device_name": "Sensor 7",
    "feature_set": "envsns",
    "alarm_id": 0,
    "alarm_type": "high_temperature",
    "label": "Temperature high",
    "severity": "warning",
    "occurrence_count": 1,
    "started_at": "2026-11-12T10:00:00+00:00",
    "tripped_at": "2026-11-12T10:00:00+00:00",
    "returned_to_normal": False,
    "rtn_at": None,
    "acknowledged": False,
    "acknowledged_at": None,
}


def _vectors() -> dict[str, dict]:
    heartbeat = make_event(
        "heartbeat",
        {
            "uptime_s": 3600,
            "nodes": {"total": 7, "online": 6},
            "alarms": {"annunciated": 1, "active_unacknowledged": 1},
            "health": {
                "state": "DEGRADED",
                "non_ok": [{"component": "mesh", "state": "DEGRADED", "reason": "1 node offline"}],
            },
            "queue": {"depth": 1, "dropped": 0},
        },
        seq=41,
        session=SESSION,
        at="2026-11-12T10:01:00+00:00",
    )
    nulls = make_event(
        "heartbeat",
        {"uptime_s": 5, "nodes": None, "alarms": None, "health": None, "queue": {"depth": 3, "dropped": 2}},
        seq=1,
        session=SESSION,
        at="2026-11-12T09:00:05+00:00",
    )
    cleared = {**ALARM, "returned_to_normal": True, "rtn_at": "2026-11-12T10:05:00+00:00"}
    acked = {**cleared, "acknowledged": True, "acknowledged_at": "2026-11-12T10:06:00+00:00"}
    alarms = [
        make_event(
            "alarm", {"transition": "raise", "alarm": ALARM}, seq=42, session=SESSION, at="2026-11-12T10:00:00+00:00"
        ),
        make_event(
            "alarm", {"transition": "clear", "alarm": cleared}, seq=43, session=SESSION, at="2026-11-12T10:05:00+00:00"
        ),
        make_event(
            "alarm", {"transition": "ack", "alarm": acked}, seq=44, session=SESSION, at="2026-11-12T10:06:00+00:00"
        ),
    ]
    state = make_event(
        "alarm_state", {"resync_id": "rq-1", "alarms": [ALARM]}, seq=45, session=SESSION, at="2026-11-12T10:07:00+00:00"
    )
    sent = "2026-11-12T10:07:01+00:00"
    return {
        "heartbeat": make_batch([heartbeat], gateway=GATEWAY, sent_at=sent),
        "heartbeat-nulls": make_batch([nulls], gateway={**GATEWAY, "name": None, "product": None}, sent_at=sent),
        "alarm-lifecycle": make_batch(alarms, gateway=GATEWAY, sent_at=sent),
        "alarm-state": make_batch([state], gateway=GATEWAY, sent_at=sent),
    }


def _write_or_compare(path: Path, value: dict) -> None:
    text = json.dumps(value, indent=2, sort_keys=True) + "\n"
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        path.write_text(text)
        pytest.skip(f"wrote {path.name}")
    assert path.exists(), f"{path.name} is missing; run with UPDATE_SNAPSHOTS=1"
    assert json.loads(path.read_text()) == value, f"{path.name} is stale; run with UPDATE_SNAPSHOTS=1 if intended"


def test_committed_schema_is_generated_from_the_models() -> None:
    _write_or_compare(SCHEMA_FILE, payload.json_schema())


def test_schema_is_marked_experimental() -> None:
    schema = json.loads(SCHEMA_FILE.read_text())
    assert schema["x-stability"] == "experimental"
    assert schema["$id"] == "nodescale.connector/1"
    assert schema["properties"]["stability"]["const"] == "experimental"


@pytest.mark.parametrize("name", sorted(_vectors()))
def test_golden_vectors(name: str) -> None:
    vector = _vectors()[name]
    _write_or_compare(VECTORS / f"{name}.json", vector)
    ConnectorBatch.model_validate(json.loads((VECTORS / f"{name}.json").read_text()))


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b.update(schema="nodescale.connector/0"),
        lambda b: b.update(events=[]),
        lambda b: b["events"][0].update(kind="unknown"),
        lambda b: b["events"][0].update(seq=0),
        lambda b: b["events"][0]["data"].update(extra=1),
        lambda b: b["gateway"].pop("id"),
    ],
    ids=["schema", "no-events", "kind", "seq", "extra-field", "no-gateway-id"],
)
def test_the_models_refuse_what_the_schema_refuses(change) -> None:
    batch = json.loads(json.dumps(_vectors()["heartbeat"]))
    change(batch)
    with pytest.raises(ValidationError):
        ConnectorBatch.model_validate(batch)
