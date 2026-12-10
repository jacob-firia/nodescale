# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build the gateway's maintained fleet read models: device summaries and fleet aggregates.

The endpoint families these serve rebuild their answer from the whole fleet per
request. At 600 devices that is 105ms for the device list and 100-400ms for each
aggregate, paid again on every poll tick of every open dashboard even when
nothing has changed. These models move the work to where the state changes.

The core builds its own two: the device summaries and the dashboard's slot in
the ``FleetAggregateService``. A pack adds aggregates of its own by name
(``PackServices.fleet_aggregates``); each builder is called once here with a
``FleetReadContext``, and may hand back a maintained per-device read model of
its own through ``add_rows``, which the lifespan then marks dirty on each poll
and alarm change as it does the device summaries.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.composition.contract import FleetReadContext
from src.composition.errors import PackConflictError
from src.core.devices.aggregate.fleet_aggregate_service import DASHBOARD
from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.queries.list_devices import AlarmCounts

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from src.core.devices.aggregate.fleet_aggregate_service import AggregateParts

__all__ = ["check_fleet_aggregates", "init_read_models", "read_alarm_counts"]

log = logging.getLogger(__name__)


def check_fleet_aggregates(given_by: Iterable[tuple[str, Mapping[str, Any]]]) -> None:
    """Raise ``PackConflictError`` when two packs give a fleet aggregate one name, or one takes the core's.

    ``given_by`` pairs each pack's id with the ``fleet_aggregates`` one of its
    lifespan builders returned. A pack may give a name again; the last one wins.
    """
    given = list(given_by)
    owners: dict[str, list[str]] = {}
    for pack_id, aggregates in given:
        for name in aggregates:
            claimants = owners.setdefault(name, [])
            if pack_id not in claimants:
                claimants.append(pack_id)
    clashes = [
        f"fleet aggregate {name!r} is given by {' and '.join(who)}" for name, who in owners.items() if len(who) > 1
    ]
    clashes += [
        f"fleet aggregate {DASHBOARD!r} is the core's own, and {pack_id} gives it"
        for pack_id, aggregates in given
        if DASHBOARD in aggregates
    ]
    if clashes:
        raise PackConflictError(clashes)


def init_read_models(
    *,
    store: Any,
    node_registry: Any,
    alarm_registry: Any,
    commands_manager: Any,
    device_registry: Any,
    view_model_cache: Any,
    cache_enabled: Callable[[], bool],
    setup_incomplete: Callable[[str], bool] | None = None,
    pack_aggregates: Iterable[tuple[str, Mapping[str, Callable[[FleetReadContext], AggregateParts[Any]]]]] = (),
) -> tuple[Any, tuple[Any, ...], Any]:
    """Build the maintained device-summary and fleet-aggregate read models.

    Returns ``(device_summary_service, pack_rows, fleet_aggregate_service)``,
    where ``pack_rows`` are the maintained per-device read models the packs'
    aggregates handed back. If construction fails it returns
    ``(None, (), None)``: the routes keep their inline build path, so a gateway
    that cannot build the models serves correct, slow answers rather than no
    answers. Two packs giving one aggregate name is a mistake in the product's
    pack list, not a failure to build, so it raises ``PackConflictError``.
    """
    pack_aggregates = list(pack_aggregates)
    check_fleet_aggregates(pack_aggregates)
    try:
        from src.core.devices.aggregate.device_summary_service import DeviceSummaryService
        from src.core.devices.aggregate.fleet_aggregate_service import ChangeCount, FleetAggregateService

        def _alarm_counts(node_id: str) -> AlarmCounts:
            return read_alarm_counts(alarm_registry, node_id)

        summaries = DeviceSummaryService(
            store=store,
            node_registry=node_registry,
            get_alarm_counts_fn=_alarm_counts,
            commands_manager=commands_manager,
            setup_incomplete_fn=setup_incomplete,
        )
        if setup_incomplete is not None:  # a rename and the service stamp move the Setup status
            store.register_observer(NodeConfig, summaries.config_written)

        # Which devices a filter selects, and what each is configured as, is
        # decided by their configuration, which the view-model cache's version
        # does not cover: a config can arrive or go between two polls of its
        # device.
        config_generation = ChangeCount()
        store.register_observer(NodeConfig, config_generation.bump)

        def _serve_from_cache() -> bool:
            # No cache at all (its construction failed) reads as switched off:
            # the aggregates then compute from the live twins, as they would
            # with the operator setting off.
            return view_model_cache is not None and cache_enabled()

        pack_rows: list[Any] = []
        context = FleetReadContext(
            store=store,
            node_registry=node_registry,
            alarm_registry=alarm_registry,
            view_model_cache=view_model_cache,
            device_registry=device_registry,
            config_generation=config_generation,
            add_rows=pack_rows.append,
        )
        aggregates = FleetAggregateService(
            cache_enabled=_serve_from_cache,
            aggregates={name: build(context) for _, given in pack_aggregates for name, build in given.items()},
            # The dashboard's counts read the cached view models; which devices
            # a filter selects reads the configuration and each node's type.
            dashboard_version_of=lambda: (view_model_cache.version, config_generation()),
        )
        log.info("Read models initialized (device summaries + fleet aggregates %s)", list(aggregates.names()))
    except Exception:
        log.exception("Read-model init failed — endpoints keep their inline build path")
        return (None, (), None)
    return (summaries, tuple(pack_rows), aggregates)


def read_alarm_counts(alarm_registry: Any, node_id: str) -> AlarmCounts:
    """The alarm registry's counts for one node, including ``annunciated``.

    Same shape as ``_make_alarm_counts_fn`` in the list route — the parity test
    compares the two paths, so they must read the registry identically. A
    registry that cannot answer yields zeros rather than raising: a summary
    missing its alarm counts is wrong in one field, while an exception here
    takes out the whole list.
    """
    if not alarm_registry:
        return AlarmCounts(0, 0, 0, 0)
    try:
        counts = alarm_registry.get_alarm_counts(node_id)
    except Exception:  # noqa: BLE001 — a summary missing its alarm counts is
        # wrong in one field; raising here takes out the whole list.
        return AlarmCounts(0, 0, 0, 0)
    return AlarmCounts(
        active_unacknowledged=counts.get("active_unacknowledged", 0),
        active_acknowledged=counts.get("active_acknowledged", 0),
        rtn=counts.get("rtn", 0),
        annunciated=counts.get("annunciated", 0),
    )
