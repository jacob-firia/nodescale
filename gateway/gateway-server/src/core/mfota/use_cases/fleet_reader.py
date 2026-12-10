# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Read the facts a campaign needs about each node from the device twins."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.devices.node_queries import get_all_configs, get_config
from src.core.firmware.constants import APP_PROCESSOR
from src.core.firmware.rules import get_firmware_properties
from src.core.firmware.rules.image_targets import IMAGE_TARGETS
from src.core.firmware.rules.mesh_depth import compute_node_depths, extract_ip_from_uri
from src.core.mfota.entities import NodeFacts
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Iterable

APP_FEATURE = "app"


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _int(value: Any) -> int | None:
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _runs_apps(node: Any, app: dict[str, Any] | None) -> bool | None:
    """Whether the node reports the ``app`` set; None when it has reported no sets yet."""
    if node is None:
        return None
    if app is not None:
        return True
    return False if node.get_feature_data(NODE_SET) is not None else None


def read_node_facts(
    *,
    store: Any,
    node_registry: Any,
    processor: str,
    node_ids: Iterable[str] | None = None,
    depths: dict[str, int] | None = None,
) -> list[NodeFacts]:
    """Facts for every commissioned node, or only ``node_ids`` when given,
    with ``processor``'s OTA words.

    Given ``node_ids``, each is looked up by id, in that order, so a job's
    own nodes cost the same on any fleet size; an id with no config is left
    out. A node with no registry entry (never polled since the gateway
    started) still appears, with nothing reported.
    """
    props = get_firmware_properties(processor) if processor != APP_PROCESSOR else None
    targets = IMAGE_TARGETS.all()
    if node_ids is None:
        configs = get_all_configs(store)
    else:
        configs = [c for w in dict.fromkeys(node_ids) if (c := get_config(store, w)) is not None]
    facts: list[NodeFacts] = []
    for cfg in configs:
        node = node_registry.get(cfg.device_id) if node_registry is not None else None
        node_props: dict[str, Any] = (node.get_feature_data(NODE_SET) if node is not None else None) or {}
        app: dict[str, Any] | None = node.get_feature_data(APP_FEATURE) if node is not None else None
        last_seen = node.connectivity.last_seen if node is not None else None
        if props is not None:
            goal: float | str | None = _num(node_props.get(props.target))
            pct, state, error = (
                _int(node_props.get(props.progress)),
                _int(node_props.get(props.state)),
                _int(node_props.get(props.error)),
            )
            armed = _num(node_props.get(props.armed)) if props.armed else None
        else:
            words = app or {}
            goal = words.get("set") if isinstance(words.get("set"), str) else None
            pct, state, error = _int(words.get("pct")), _int(words.get("sta")), _int(words.get("err"))
            armed = None
        app_cur = (app or {}).get("cur")
        facts.append(
            NodeFacts(
                node_id=cfg.node_id,
                name=cfg.name or cfg.node_id,
                device_type=node.device_type if node is not None else None,
                online=bool(node is not None and node.is_online),
                last_seen=datetime.fromtimestamp(float(last_seen), tz=UTC) if last_seen is not None else None,
                goal=goal,
                pct=pct,
                state=state,
                error=error,
                armed=armed,
                processor=processor,
                versions={t.id: _num(node_props.get(t.properties.current)) for t in targets},
                depth=(depths or {}).get(cfg.node_id),
                mesh_id=node.connectivity.mesh if node is not None else None,
                app_cur=app_cur if isinstance(app_cur, str) and app_cur else None,
                runs_apps=_runs_apps(node, app),
            )
        )
    return facts


def read_poll_cycles(*, store: Any, mesh_service: Any, node_ids: Iterable[str]) -> dict[str, float]:
    """Seconds between polls of each node, as its mesh twin schedules them: the mesh's
    measured poll cycle (the mean of the last few), else the configured interval; {} when
    the mesh is not there to ask."""
    if mesh_service is None:
        return {}
    wanted = set(node_ids)
    cycles: dict[str, float] = {}
    for cfg in get_all_configs(store):
        if cfg.node_id not in wanted:
            continue
        node = mesh_service.get_node(cfg.device_id)
        period = getattr(node, "effective_poll_interval_sec", None) if node is not None else None
        if isinstance(period, int | float) and period > 0:
            cycles[cfg.node_id] = float(period)
    return cycles


async def read_depths(*, store: Any, mesh_service: Any, node_ids: Iterable[str]) -> dict[str, int]:
    """Hop depth per node from the border router's routing graph; {} when unavailable.

    In the background: a campaign's status is read on every poll of the
    Firmware screens, and on Thread a ``cached`` read with no sweep in the last
    five minutes (the first one after a restart) waits for a sweep, at least
    the 5 s a network diagnostic takes. This read answers with the gateway's
    tables, the last sweep and the nodes' own uplink reports, and starts the
    sweep; the screen's next poll sees it.
    """
    topology = await mesh_service.get_topology("background")
    if not topology:
        return {}
    wanted = set(node_ids)
    ipv6_by_node: dict[str, str] = {}
    for cfg in get_all_configs(store):
        if cfg.node_id not in wanted:
            continue
        node = mesh_service.get_node(cfg.device_id)
        ipv6 = extract_ip_from_uri(getattr(node, "uri", None)) if node is not None else None
        if ipv6:
            ipv6_by_node[cfg.node_id] = ipv6
    return compute_node_depths(topology, ipv6_by_node)
