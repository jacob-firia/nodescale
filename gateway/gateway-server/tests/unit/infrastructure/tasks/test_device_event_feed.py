# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a pack adds to the cloud's activity feed (``telemetry.device_event``).

A pack ships event kinds of its own on the feed (``PackRegistration.feed_events``),
each line with the fields the pack gives it from the event, and names commands
whose ``command_issued`` stays off the feed (``feed_quiet_commands``). These
tests compose a pack made up here, never a product's.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, cast
from uuid import UUID, uuid4

import pytest

from src.composition.contract import PackRegistration
from src.composition.pack_registries import reset_to
from src.infrastructure.tasks.telemetry_emitters import DeviceEventTelemetryEmitter

pytestmark = pytest.mark.unit

_LOGGER = "telemetry.device_event"


@dataclass
class _Event:
    """The attributes of a ``DeviceEvent`` the emitter reads, with plain strings for its enums."""

    event_kind: str
    value: Any = None
    request_id: str | None = None
    source_kind: str = "system"
    event_id: UUID = field(default_factory=uuid4)
    device_id: str = "fleet"
    feature_set: str | None = None
    property_name: str | None = None
    source_actor: str | None = None
    outcome: str = "sent"
    message: str | None = None


def _reading_fields(event: Any) -> dict[str, Any]:
    return {"reading": event.value, "event_kind": "overwritten?"}


def _broken_fields(event: Any) -> dict[str, Any]:
    raise RuntimeError("no fields")


_PACK = PackRegistration(
    id="feedpack",
    feed_events={"reading_taken": _reading_fields, "lamp_lit": None, "fields_broken": _broken_fields},
    feed_quiet_commands=frozenset({"take_reading"}),
)


@pytest.fixture(autouse=True)
def _composed() -> None:
    reset_to([_PACK])


def _ship(caplog: pytest.LogCaptureFixture, *events: _Event) -> list[dict[str, Any]]:
    """The feed lines these events produce, in order."""
    caplog.set_level(logging.DEBUG, logger=_LOGGER)
    emitter = DeviceEventTelemetryEmitter()
    for event in events:
        emitter.on_device_event(event)
    return [cast("dict[str, Any]", r.msg)["data"] for r in caplog.records if r.name == _LOGGER]


def test_a_packs_event_ships_with_the_fields_it_gives_after_the_cores(caplog: pytest.LogCaptureFixture) -> None:
    (line,) = _ship(caplog, _Event("reading_taken", value=21.5))
    assert line["reading"] == 21.5
    # Never over a core field.
    assert line["event_kind"] == "reading_taken"
    assert list(line)[-1] == "reading"


def test_a_packs_event_without_fields_ships_with_the_cores(caplog: pytest.LogCaptureFixture) -> None:
    (line,) = _ship(caplog, _Event("lamp_lit", value=True))
    assert line["event_kind"] == "lamp_lit"
    assert "reading" not in line


def test_fields_that_fail_cost_only_themselves(caplog: pytest.LogCaptureFixture) -> None:
    assert [line["event_kind"] for line in _ship(caplog, _Event("fields_broken", value=1))] == ["fields_broken"]


def test_a_kind_no_composed_pack_ships_stays_off(caplog: pytest.LogCaptureFixture) -> None:
    reset_to([])
    assert _ship(caplog, _Event("reading_taken", value=21.5), _Event("lamp_lit")) == []


def test_a_quiet_command_stays_off_and_another_ships(caplog: pytest.LogCaptureFixture) -> None:
    def issued(command: str, request_id: str) -> _Event:
        return _Event(
            "command_issued",
            value={"command_kind": command, "targets": (), "target_mode": None, "preset": None},
            request_id=request_id,
            source_kind="operator",
        )

    shipped = _ship(caplog, issued("take_reading", "cmd:1"), issued("firmware_rollout", "cmd:2"))
    assert [line["command_kind"] for line in shipped] == ["firmware_rollout"]


def test_two_packs_shipping_one_kind_stop_startup() -> None:
    other = PackRegistration(id="other", feed_events={"lamp_lit": None})
    with pytest.raises(ValueError, match="lamp_lit"):
        reset_to([_PACK, other])
