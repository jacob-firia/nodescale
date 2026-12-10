# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The demo pack's lifespan services: the environmental sensor's trends.

The core calls ``build_demo_services`` from its lifespan, through the demo
registration's ``lifespan_services`` field. It keeps one ``EnvTrendsRegistry``,
fills it from each poll (an ingestion handler), publishes it on ``app.state``
for the trend route (``ENV_TRENDS_REGISTRY``) and drops a deleted device's
series.
"""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING

from src.composition.contract import PackServices
from src.packs.demo.env_trends_handler import make_env_trends_handler
from src.packs.demo.env_trends_registry import EnvTrendsRegistry

if TYPE_CHECKING:
    from src.composition.contract import LifespanContext

#: The ``app.state`` name the trend route reads the registry under.
ENV_TRENDS_REGISTRY = "env_trends_registry"


def build_demo_services(_ctx: LifespanContext) -> PackServices:
    """Start the sensor's trend series and hand the core what reads and clears them."""
    registry = EnvTrendsRegistry(window_size=24)
    return PackServices(
        ingestion_handlers=[functools.partial(make_env_trends_handler, registry)],
        provided={ENV_TRENDS_REGISTRY: registry},
        # The series are keyed by MAC, the device id every poll carries.
        on_device_removed=[lambda _node_id, mac: registry.remove(mac)],
    )
