# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's fleet aggregates are built with the read context, and two claims to one name stop startup."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from src.composition.errors import PackConflictError
from src.composition.read_models import check_fleet_aggregates, init_read_models
from src.core.devices.aggregate.fleet_aggregate_service import AggregateParts

if TYPE_CHECKING:
    from src.composition.contract import FleetReadContext


class _Store:
    def __init__(self) -> None:
        self.observers: list[tuple[Any, Any]] = []

    def register_observer(self, record: Any, observer: Any) -> None:
        self.observers.append((record, observer))


class _Cache:
    version = 7


def _parts(answer: str) -> AggregateParts[str]:
    return AggregateParts(
        from_scratch=lambda: f"{answer} from scratch",
        fleet_part=lambda: answer,
        version_of=lambda: 1,
        finish=lambda part: part,
    )


def _build(**overrides: Any) -> tuple[Any, tuple[Any, ...], Any]:
    arguments: dict[str, Any] = {
        "store": _Store(),
        "node_registry": object(),
        "alarm_registry": None,
        "commands_manager": None,
        "device_registry": "devices",
        "view_model_cache": _Cache(),
        "cache_enabled": lambda: True,
        **overrides,
    }
    return init_read_models(**arguments)


def test_with_no_pack_aggregate_the_core_serves_only_its_dashboard() -> None:
    summaries, rows, aggregates = _build()

    assert summaries is not None
    assert rows == ()
    assert aggregates.names() == ()
    assert list(aggregates.stats()) == ["dashboard"]


def test_a_pack_aggregate_is_built_once_with_the_read_context_and_served_by_name() -> None:
    seen: list[FleetReadContext] = []
    maintained = object()

    def build(context: FleetReadContext) -> AggregateParts[str]:
        seen.append(context)
        context.add_rows(maintained)
        return _parts("counted")

    _, rows, aggregates = _build(pack_aggregates=[("probe", {"count": build})])

    assert len(seen) == 1
    context = seen[0]
    assert context.device_registry == "devices"
    assert context.config_generation() == 0
    assert rows == (maintained,)
    assert aggregates.get("count") == "counted"


def test_the_config_generation_moves_on_every_configuration_write() -> None:
    store = _Store()
    seen: list[FleetReadContext] = []

    def build(context: FleetReadContext) -> AggregateParts[str]:
        seen.append(context)
        return _parts("counted")

    _build(store=store, pack_aggregates=[("probe", {"count": build})])
    for _, observer in store.observers:
        observer(None)

    assert seen[0].config_generation() == 1


def test_a_builder_that_fails_leaves_the_routes_on_their_inline_path() -> None:
    def build(context: FleetReadContext) -> AggregateParts[str]:
        raise RuntimeError("no fleet today")

    assert _build(pack_aggregates=[("probe", {"count": build})]) == (None, (), None)


def test_two_packs_giving_one_name_stop_startup_even_though_building_is_best_effort() -> None:
    with pytest.raises(PackConflictError) as raised:
        _build(pack_aggregates=[("first", {"count": _parts}), ("second", {"count": _parts})])

    assert raised.value.clashes == ("fleet aggregate 'count' is given by first and second",)


def test_a_pack_may_not_take_the_dashboards_name() -> None:
    with pytest.raises(PackConflictError) as raised:
        check_fleet_aggregates([("probe", {"dashboard": _parts})])

    assert raised.value.clashes == ("fleet aggregate 'dashboard' is the core's own, and probe gives it",)


def test_one_pack_giving_a_name_twice_is_no_clash() -> None:
    check_fleet_aggregates([("probe", {"count": _parts}), ("probe", {"count": _parts})])
