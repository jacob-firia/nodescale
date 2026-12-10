# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The connector as the gateway wires it: what it names itself as to a receiver, and its alarm records."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import httpx
import respx

from src.core.alarms.use_cases import alarm_record
from src.core.alarms.use_cases.alarm_manager import AlarmEvent, AlarmRegistry
from src.infrastructure.connector import wiring

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

URL = "https://receiver.example/in"


@respx.mock
async def test_the_wired_transport_names_the_gateway_and_its_version(tmp_path: Path) -> None:
    route = respx.post(URL).mock(return_value=httpx.Response(204))
    settings = SimpleNamespace(
        CONNECTOR_SETTINGS_PATH=str(tmp_path / "connector.json"), SW_VERSION="1.2.3", CONNECTOR_ALLOW_HTTP=False
    )
    _service, transport = wiring._build(SimpleNamespace(state=SimpleNamespace()), settings)
    try:
        await transport.post(URL, "", b"{}")
    finally:
        await transport.aclose()
    assert route.calls.last.request.headers["user-agent"] == "nodescale-gateway/1.2.3"


def test_an_alarm_whose_severity_fails_is_still_sent_with_null_severity(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A lost raise or clear would leave the alarm open at the receiver; a null tier does not."""

    def fail(**_: Any) -> str:
        raise RuntimeError("no tier")

    monkeypatch.setattr(alarm_record, "classify_alarm_severity_from_state", fail)
    sent: list[tuple[str, dict[str, Any]]] = []
    service = SimpleNamespace(settings=SimpleNamespace(enabled=True), on_alarm=lambda t, r: sent.append((t, r)))
    registry = AlarmRegistry(history_duration_hours=24)
    registry.add_transition_listener(wiring._alarm_listener(service, None))  # type: ignore[arg-type]
    manager = registry.get_or_create("node-1")

    with caplog.at_level(logging.ERROR, logger=wiring.__name__):
        for active in (True, False):
            manager.process_alarm_events(
                [
                    AlarmEvent(
                        node_id="node-1",
                        alarm_id=0,
                        is_active=active,
                        causality="binary",
                        event_type="alarm_active" if active else "alarm_rtn",
                        feature_set="envsns",
                    )
                ]
            )

    assert [(t, r["severity"]) for t, r in sent] == [("raise", None), ("clear", None)]
    assert [r.levelno for r in caplog.records if r.name == wiring.__name__] == [logging.ERROR]
