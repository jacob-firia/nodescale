# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alarms context composition — service construction wired at app startup.

The composition root in ``src/app.py`` calls ``build_alarm_config_cache``
once the Store is hydrated and seeded, then ``build_alarm_system`` to bring
up ``AlarmRegistry``. The alarm cache holds each device's thresholds, which
the threshold source a pack builds (``src.core.alarms.threshold_source``)
writes and keeps current; it is built here, once, with the cache.

``build_alarm_catalog`` is the single explicit site that registers the
per-feature-set alarm vocabulary (the :class:`AlarmCatalog` seam). It exists
here so a product composition root wires the alarm catalog exactly as it wires
the alarm registry.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.core.alarms.catalog import AlarmCatalog
    from src.core.alarms.use_cases.alarm_manager import AlarmConfigCache

log = logging.getLogger(__name__)


def build_alarm_catalog() -> AlarmCatalog:
    """Build the composed :class:`AlarmCatalog` for this product.

    Copies every registered per-feature-set alarm catalog (the core's, then
    those the packs declared through ``register_alarm_catalogs``) into a fresh
    registry. The alarm engine degrades to its core defaults for any
    unregistered board.
    """
    from src.core.alarms.catalog import DEFAULT_ALARM_CATALOG, AlarmCatalog

    catalog = AlarmCatalog()
    for feature_set in DEFAULT_ALARM_CATALOG.feature_sets():
        entry = DEFAULT_ALARM_CATALOG.entry_for(feature_set)
        if entry is not None:
            catalog.register(entry)
    return catalog


def build_alarm_config_cache(store: Any) -> AlarmConfigCache:
    """Create the AlarmConfigCache and the threshold source that fills it.

    The source is built from the Store, which is hydrated before the cache
    exists, so the source writes every device's thresholds now and keeps them
    current through its own Store observers. A product whose packs build no
    source holds no thresholds.
    """
    from src.core.alarms.threshold_source import AlarmThresholdContext, alarm_threshold_builder
    from src.core.alarms.use_cases.alarm_manager import AlarmConfigCache

    alarm_config_cache = AlarmConfigCache()
    builder = alarm_threshold_builder()
    if builder is None:
        log.info("AlarmConfigCache has no threshold source: no device has alarm thresholds")
        return alarm_config_cache
    alarm_config_cache.attach_source(builder(AlarmThresholdContext(store=store, thresholds=alarm_config_cache)))
    return alarm_config_cache


def build_alarm_system(store: Any, alarm_config_cache: Any) -> Any:
    """Initialize ``AlarmRegistry`` with per-node ``AlarmManager`` instances.

    Returns the configured ``AlarmRegistry``. The caller owns the try/except
    that marks ``alarm-registry`` failed on exception.
    """
    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.devices.records import NodeConfig

    alarm_registry = AlarmRegistry(
        history_duration_hours=24,
        config_cache=alarm_config_cache,
    )
    for config in store.get_all(NodeConfig):
        alarm_registry.get_or_create(config.node_id)

    log.info("AlarmRegistry initialized with %d nodes", len(alarm_registry.all_managers()))
    return alarm_registry
