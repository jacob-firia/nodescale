# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Where the alarm engine gets each device's thresholds (``PackRegistration.alarm_thresholds``).

A test pack's source here: it gives every buoy a high-water threshold from
the Store's records and names the buoy's channels. What is tested is the
seam, how the core builds the source and asks it, not any pack's documents.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from src.composition.contract import PackRegistration
from src.composition.pack_registries import reset_to
from src.core.alarms.composition import build_alarm_config_cache
from src.core.alarms.threshold_source import AlarmThresholdContext, alarm_threshold_builder
from src.core.alarms.use_cases.alarm_domain import AlarmEvent, enrich_alarm_event
from src.core.devices.records import NodeConfig
from src.infrastructure.store.store import Store

pytestmark = pytest.mark.unit


@dataclass
class BuoySource:
    """The test pack's source: a high-water threshold on channel 1 for every buoy."""

    ctx: AlarmThresholdContext

    def __post_init__(self) -> None:
        for config in self.ctx.store.get_all(NodeConfig):
            self._label(config.node_id, config)
        self.ctx.store.register_observer(NodeConfig, lambda key, config, _source: self._label(key, config))

    def _label(self, node_id: str, config: Any) -> None:
        if config is None:
            self.ctx.thresholds.clear_node(node_id)
            return
        self.ctx.thresholds.set_thresholds_for_node(
            node_id, [{"alarm_id": 0, "channel": 1, "threshold_trip": 2.5, "description": "High water"}]
        )

    def channel_name(self, node_id: str, channel: int) -> str | None:
        return {1: "Bilge"}.get(channel)

    def describe(self, node_id: str) -> dict[str, Any]:
        return {"buoy": node_id}


def _store(*node_ids: str) -> Store:
    store = Store()
    store.register(NodeConfig)
    for node_id in node_ids:
        store.hydrate(
            NodeConfig,
            node_id,
            NodeConfig(node_id=node_id, device_id=node_id, name=node_id),
        )
    return store


def _compose() -> None:
    reset_to([PackRegistration(id="buoy", alarm_thresholds=BuoySource)])


def test_the_source_is_built_with_the_store_and_the_cache() -> None:
    _compose()
    store = _store("node-1")

    cache = build_alarm_config_cache(store)

    assert isinstance(cache.source, BuoySource)
    assert (cache.source.ctx.store, cache.source.ctx.thresholds) == (store, cache)
    assert cache.get_threshold("node-1", 0) is not None, "the source wrote what the Store held when it was built"


def test_the_source_keeps_the_thresholds_current() -> None:
    _compose()
    store = _store()
    cache = build_alarm_config_cache(store)

    store.put(NodeConfig, "node-2", NodeConfig(node_id="node-2", device_id="node-2", name="node-2"))
    assert cache.get_threshold("node-2", 0) is not None

    store.delete(NodeConfig, "node-2")
    assert cache.get_thresholds_for_node("node-2") == []


def test_an_alarm_is_named_by_the_source() -> None:
    _compose()
    cache = build_alarm_config_cache(_store("node-1"))
    event = AlarmEvent(node_id="node-1", alarm_id=0, is_active=True, causality="threshold", feature_set="buoy")

    enrichment = enrich_alarm_event(
        event, cache.get_threshold("node-1", 0), lambda ch: cache.channel_name("node-1", ch)
    )

    assert enrichment.sensor_name == "Bilge"
    assert cache.describe("node-1") == {"buoy": "node-1"}


def test_without_a_pack_no_device_has_thresholds() -> None:
    reset_to([])

    cache = build_alarm_config_cache(_store("node-1"))

    assert cache.source is None
    assert cache.get_thresholds_for_node("node-1") == []
    assert cache.channel_name("node-1", 1) is None
    assert alarm_threshold_builder() is None


def test_two_packs_with_a_source_stop_startup() -> None:
    with pytest.raises(ValueError, match="alarm threshold source"):
        reset_to(
            [
                PackRegistration(id="a", alarm_thresholds=BuoySource),
                PackRegistration(id="b", alarm_thresholds=BuoySource),
            ]
        )


@dataclass
class RuledBuoySource(BuoySource):
    """A source that also says how its thresholds are evaluated and shown (``AlarmThresholdRules``).

    Its high-water threshold is measured on the deeper of two gauges, and
    each alarm records which gauge tripped it.
    """

    def alarm_message(self, causality: str, threshold: Any, channel_names: Any) -> str:
        return f"{channel_names(threshold['channel'])} high water ({causality})"

    def alarm_value(self, threshold: Any, readings: Any) -> Any:
        return max(readings[threshold["channel"]], readings[threshold["channel"] + 1])

    def alarm_record(self, node_id: str, threshold: Any) -> dict[str, Any]:
        return {"gauge": None if threshold is None else threshold["channel"]}

    def alarm_detail(self, threshold: Any, record: Any, readings: Any) -> dict[str, Any]:
        return {"deepest": None if readings is None else max(readings)}


def test_without_rules_the_cache_evaluates_generically() -> None:
    _compose()
    cache = build_alarm_config_cache(_store("node-1"))
    threshold = cache.get_threshold("node-1", 0)

    assert cache.message_formatter() is None
    assert cache.alarm_value(threshold, [1.0, 2.0, 3.0]) == 2.0
    assert cache.alarm_record("node-1", threshold) == {}
    assert cache.alarm_detail(threshold, {}, [1.0, 2.0]) == {}


def test_a_source_s_rules_evaluate_its_thresholds() -> None:
    reset_to([PackRegistration(id="buoy", alarm_thresholds=RuledBuoySource)])
    cache = build_alarm_config_cache(_store("node-1"))
    threshold = cache.get_threshold("node-1", 0)
    event = AlarmEvent(node_id="node-1", alarm_id=0, is_active=True, causality="threshold", feature_set="buoy")

    enrichment = enrich_alarm_event(
        event,
        threshold,
        lambda ch: cache.channel_name("node-1", ch),
        format_message=cache.message_formatter(),
        record=cache.alarm_record("node-1", threshold),
    )

    assert enrichment.message == "Bilge high water (threshold)"
    assert enrichment.detail == {"gauge": 1}
    assert cache.alarm_value(threshold, [0.5, 2.0, 3.0]) == 3.0
    assert cache.alarm_record("node-1", None) == {"gauge": None}
    assert cache.alarm_detail(threshold, {}, [0.5, 4.0]) == {"deepest": 4.0}
