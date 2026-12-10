# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Device domain primitives — typed IDs, status union, value objects, and ports.

Re-exports all public symbols from the devices domain sub-modules so that
importers can use `from src.core.devices import X` for the canonical names.

Alarm domain entities (AlarmConfig, AlarmEvent, AlarmState, …) live in
`src.core.alarms.entities`: the alarms context owns them.
"""

from .geo_position import GeoPosition as GeoPosition
from .node_id import DeviceId as DeviceId
from .node_id import NodeId as NodeId
from .node_id import make_device_id as make_device_id
from .node_id import make_node_id as make_node_id
from .node_status import Acknowledged as Acknowledged
from .node_status import Alarm as Alarm
from .node_status import NodeStatusVariant as NodeStatusVariant
from .node_status import Offline as Offline
from .node_status import Online as Online
from .node_status import Pending as Pending
from .node_status import ReturnedToNormal as ReturnedToNormal
from .node_status import status_label as status_label
from .temperature_stats import TemperatureStats as TemperatureStats

__all__ = [
    "Acknowledged",
    "Alarm",
    "DeviceId",
    "GeoPosition",
    "NodeId",
    "NodeStatusVariant",
    "Offline",
    "Online",
    "Pending",
    "ReturnedToNormal",
    "TemperatureStats",
    "make_device_id",
    "make_node_id",
    "status_label",
]
