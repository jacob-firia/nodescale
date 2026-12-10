# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's view context fills the gateway context; the core fills only its own fields; two stop startup."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest

from src.composition.contract import PackServices
from src.composition.errors import PackConflictError
from src.composition.view_context import compose_gateway_context, composed_view_context
from src.core.devices.use_cases.services.gateway_context_service import GatewayContextService
from src.core.shared.clock import TestClock, reset_clock, set_clock

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


class _Source:
    """A view context that records the clock it was asked at and adds one field per device."""

    def __init__(self) -> None:
        self.asked_at: list[datetime] = []
        self.handed: list[dict[str, Any]] = []

    def base(self, now: datetime) -> dict[str, Any]:
        self.asked_at.append(now)
        return {"site_word": "fleet"}

    def for_node(self, node: Any, base: Any) -> dict[str, Any]:
        self.handed.append(dict(base))
        return {"device_word": node.device_id}


def _node(device_id: str = "AA:BB", last_seen: float | None = None) -> Any:
    return SimpleNamespace(device_id=device_id, connectivity=SimpleNamespace(last_seen=last_seen))


@pytest.fixture
def clock() -> Iterator[TestClock]:
    test_clock = TestClock(NOW.timestamp())
    set_clock(test_clock)
    yield test_clock
    reset_clock()


def test_without_a_view_context_there_is_no_fleet_context_and_only_the_core_fields() -> None:
    service = GatewayContextService()
    assert service.build_base() is None
    ctx = service.build_for_node(_node(last_seen=NOW.timestamp()))
    assert ctx == {"last_seen_iso": NOW.isoformat()}


def test_the_view_context_gives_the_fleet_part_at_the_gateway_clock(clock: Any) -> None:
    source = _Source()
    assert GatewayContextService(source).build_base() == {"site_word": "fleet"}
    assert source.asked_at == [NOW]


def test_a_device_context_layers_the_core_fields_then_the_view_contexts_own() -> None:
    source = _Source()
    manager = SimpleNamespace(
        get_existing_sync_manager=lambda _id: SimpleNamespace(get_all_property_sync_states=lambda: {"set": {"p": 1}})
    )
    service = GatewayContextService(source, commands_manager=manager)
    ctx = service.build_for_node(_node("AA:BB", last_seen=NOW.timestamp()), base={"site_word": "given"})
    assert ctx == {
        "site_word": "given",
        "last_seen_iso": NOW.isoformat(),
        "sync_states": {"set": {"p": 1}},
        "device_word": "AA:BB",
    }
    # The view context sees the merged context, the core's fields included.
    assert source.handed == [{"site_word": "given", "last_seen_iso": NOW.isoformat(), "sync_states": {"set": {"p": 1}}}]


def test_the_composed_service_reads_the_one_pack_view_context() -> None:
    source = _Source()
    built = [("first", PackServices()), ("second", PackServices(view_context=source))]
    assert composed_view_context(built) is source
    assert compose_gateway_context(built).build_for_node(_node())["device_word"] == "AA:BB"


def test_no_pack_view_context_composes_none() -> None:
    assert composed_view_context([("first", PackServices())]) is None


def test_two_packs_giving_a_view_context_stop_startup() -> None:
    built = [("first", PackServices(view_context=_Source())), ("second", PackServices(view_context=_Source()))]
    with pytest.raises(PackConflictError, match="view_context is given by first and second"):
        composed_view_context(built)
