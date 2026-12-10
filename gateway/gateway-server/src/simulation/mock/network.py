# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MockNetwork orchestrator for managing the mock network lifecycle."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from src.mesh.wire import ALL_NODES, COAP_PORT
from src.simulation.mock.addressing import mock_node_addr
from src.simulation.mock.behaviors.world_tags import WorldTagRegistry
from src.simulation.mock.core.base_node import MockNode
from src.simulation.mock.core.node_registry import NodeRegistry
from src.simulation.mock.scenarios.factory import NodeFactory
from src.simulation.mock.scenarios.loader import ScenarioError, ScenarioLoader

if TYPE_CHECKING:
    import uvicorn

    from src.mesh.coap_rpc import CoAPRPC
    from src.mesh.udp6_rpc import UDP6RPC
    from src.simulation.mock.behaviors.tag_scanner import TagScanner
    from src.simulation.mock.scenarios.schema import ScenarioConfig

log = logging.getLogger(__name__)


def set_property_override(node: MockNode, feature_set: str, prop: str, value: object) -> None:
    """Set a property override on a mock node (takes effect on next poll).

    The override replaces what the node reports for the property, whatever it
    generates; a pack's mock verbs set their properties through it too.
    """
    if feature_set not in node._property_overrides:
        node._property_overrides[feature_set] = {}
    node._property_overrides[feature_set][prop] = value


def _cmd_set_online(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    node.online = args.get("online", True)
    return {"success": True, "online": node.online}


def _fleet_offline(network: MockNetwork, _args: dict[str, Any]) -> dict[str, Any]:
    """Take every registered node offline. No-op on an empty fleet."""
    nodes = network.registry.get_all()
    for node in nodes:
        node.online = False
    return {"success": True, "command": "fleet_offline", "affected": len(nodes)}


def _fleet_online(network: MockNetwork, _args: dict[str, Any]) -> dict[str, Any]:
    """Bring every registered node back online. No-op on an empty fleet."""
    nodes = network.registry.get_all()
    for node in nodes:
        node.online = True
    return {"success": True, "command": "fleet_online", "affected": len(nodes)}


_NO_LINK_KNOB = (
    "link quality needs the in-memory mesh (the mock mesh src/cli/serve/run.py serves); real CoAP sockets have no delay"
)


def _parse_link_quality(args: dict[str, Any]) -> tuple[float, tuple[float, float] | None]:
    """Read ``loss_rate`` and ``delay_ms`` into the link's own units.

    ``delay_ms`` is one number for a fixed delay or ``[min, max]`` for a delay
    drawn per request; milliseconds because that is how a person reads a
    round trip. Omitted, the link has no delay. Everything is checked here,
    before any node changes, so a typo never leaves half a fleet slowed.
    """
    loss = args.get("loss_rate", 0.0)
    if isinstance(loss, bool) or not isinstance(loss, int | float) or not 0.0 <= loss <= 1.0:
        msg = f"loss_rate must be a number from 0 to 1, got {loss!r}"
        raise ValueError(msg)

    delay = args.get("delay_ms")
    if delay is None:
        return float(loss), None
    bounds = delay if isinstance(delay, list) else [delay]
    if len(bounds) not in (1, 2) or any(isinstance(b, bool) or not isinstance(b, int | float) for b in bounds):
        msg = f"delay_ms must be a number or [min, max] in milliseconds, got {delay!r}"
        raise ValueError(msg)
    lo, hi = float(bounds[0]), float(bounds[-1])
    if lo < 0 or hi < lo:
        msg = f"delay_ms must satisfy 0 <= min <= max, got {delay!r}"
        raise ValueError(msg)
    return float(loss), (lo / 1000, hi / 1000)


def _apply_link_quality(node: MockNode, loss: float, delay_s: tuple[float, float] | None) -> bool:
    """Set one node's link; False when its transport has no link to set."""
    if getattr(node.rpc, "set_link_quality", None) is None:
        return False
    node.simulate_link_quality(loss_rate=loss, delay_range=delay_s)
    return True


def _link_quality_echo(loss: float, delay_s: tuple[float, float] | None) -> dict[str, Any]:
    delay_ms = None if delay_s is None else [round(delay_s[0] * 1000, 3), round(delay_s[1] * 1000, 3)]
    return {"delay_ms": delay_ms, "loss_rate": loss}


def _fleet_link_quality(network: MockNetwork, args: dict[str, Any]) -> dict[str, Any]:
    """Give every node the same link: the whole mesh slow, lossy, or clean again.

    This is what makes the local mock poll like a real site. The gateway polls
    a bounded number of nodes at once, so a per-request delay stretches the
    whole poll sweep, and every write waits that long for its echo.
    """
    loss, delay_s = _parse_link_quality(args)
    nodes = network.registry.get_all()
    affected = sum(_apply_link_quality(node, loss, delay_s) for node in nodes)
    result: dict[str, Any] = {
        "success": affected == len(nodes),
        "command": "fleet_link_quality",
        "affected": affected,
        **_link_quality_echo(loss, delay_s),
    }
    if affected < len(nodes):
        result["error"] = _NO_LINK_KNOB
    return result


_FLEET_COMMAND_HANDLERS: dict[str, Callable[[MockNetwork, dict[str, Any]], dict[str, Any]]] = {
    "fleet_offline": _fleet_offline,
    "fleet_online": _fleet_online,
    "fleet_link_quality": _fleet_link_quality,
}


def _cmd_set_battery(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    """Put the node on a pack: ``soc`` (0-100) and, optionally, ``v_bat`` (V).

    The node's gauge and its firmware read the pack, not just the report: a
    low ``soc`` raises LOWBATT, and firmware that samples the pack sees
    ``v_bat``. ``reset`` releases it.
    """
    soc = int(args.get("soc", 100))
    v_bat = args.get("v_bat")
    node.hold_pack(soc=soc, v_bat=None if v_bat is None else float(v_bat))
    return {"success": True, "soc": soc, "v_bat": v_bat}


def _cmd_set_property(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    feature = args.get("feature")
    prop = args.get("prop")
    value = args.get("value")
    if not feature or not prop:
        return {"success": False, "error": "feature and prop are required"}
    set_property_override(node, feature, prop, value)
    return {"success": True, "feature": feature, "prop": prop, "value": value}


def _cmd_set_env_reading(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    """Set an environmental node's temp/humidity reading (and drift base).

    Unlike ``set_property`` (a reported-value override applied AFTER data
    generation), this drives ``EnvSensorNode.set_reading`` so the node's own
    threshold/hysteresis alarm machinery evaluates the new value — the verb the
    demo storyline uses to trip and clear a real envsns alarm. Capability-guarded
    via ``set_reading`` so a non-environmental node reports failure, not a crash.
    """
    set_reading = getattr(node, "set_reading", None)
    if set_reading is None:
        return {"success": False, "error": "Node does not support environmental readings"}
    air_temp = args.get("air_temp")
    humidity = args.get("humidity")
    if air_temp is None and humidity is None:
        return {"success": False, "error": "air_temp and/or humidity required"}
    set_reading(
        air_temp=float(air_temp) if air_temp is not None else None,
        humidity=float(humidity) if humidity is not None else None,
    )
    return {"success": True, "air_temp": air_temp, "humidity": humidity}


def _cmd_set_app_alarm(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    """Raise or clear a bit of a learned set's alarm on a node running an application bundle.

    Args: ``set`` (the set's name), ``bit``, ``active`` (true raises, false
    clears it to RTN). Capability-guarded: a node that runs no bundle, or no
    such set with an alarm block, reports failure.
    """
    set_app_alarm = getattr(node, "set_app_alarm", None)
    if set_app_alarm is None:
        return {"success": False, "error": "Node runs no application bundle"}
    name, bit = args.get("set"), args.get("bit")
    if not isinstance(name, str) or not isinstance(bit, int) or not 0 <= bit < 64:
        return {"success": False, "error": "set (a name) and bit (0 to 63) required"}
    if not set_app_alarm(name, bit, active=bool(args.get("active", True))):
        return {"success": False, "error": f"no learned set {name!r} with an alarm block"}
    return {"success": True, "set": name, "bit": bit, "active": bool(args.get("active", True))}


def _cmd_drop_writes(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    """ACK writes for a property but never apply them.

    The firmware-side silent drop: the node keeps answering 2.05 Changed, so
    the write looks delivered, but the reported value never moves. Under
    ride-every-poll that leaves the property pending forever — which is the
    only way to stage a pending or stuck property that stays staged long
    enough to look at.

    Implemented by freezing the override at whatever the node currently
    generates for the property, which is what makes it a *drop* rather than a
    write of some other value: ``reported`` keeps its pre-write value and the
    undo seed stays meaningful. ``restore_writes`` releases it.
    """
    feature, prop = args.get("feature"), args.get("prop")
    if not feature or not prop:
        return {"success": False, "error": "feature and prop are required"}
    try:
        current = node._generate_feature_data().get(feature, {}).get(prop, 0)
    except Exception:  # noqa: BLE001 — a template that cannot generate the set still freezes at 0
        current = 0
    set_property_override(node, feature, prop, current)
    return {"success": True, "feature": feature, "prop": prop, "frozen_at": current}


def _cmd_restore_writes(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    """Release a ``drop_writes`` freeze so the property tracks writes again.

    Removes the override rather than setting it to a value: an override set to
    the desired value would look like convergence while still ignoring every
    later write.
    """
    feature, prop = args.get("feature"), args.get("prop")
    if not feature or not prop:
        return {"success": False, "error": "feature and prop are required"}
    node._property_overrides.get(feature, {}).pop(prop, None)
    return {"success": True, "feature": feature, "prop": prop}


def _cmd_reset(node: MockNode, _args: dict[str, Any], network: MockNetwork) -> dict[str, Any]:
    # Connectivity is part of the state being reset. Without this, a
    # ``set_online: false`` from one test outlives the reset and the node
    # never answers again — the gateway marks it OFFLINE after
    # ``max_failed_polls`` and then only retries it once per
    # ``offline_timeout`` (30 s), so every later test reads whatever values
    # the node last reported before it was silenced. That is invisible at the
    # call site: the poll returns, the assertion just sees stale data.
    node.online = True
    # The link too: a delay left on by one test would slow every later one.
    node.simulate_link_quality()
    try:
        node._start_time = asyncio.get_running_loop().time()
    except RuntimeError:
        import time

        node._start_time = time.time()
    node.alarms_rtn_persistent = 0
    node._property_overrides.clear()
    node.release_pack()
    node.clear_received_writes()
    # Back to the firmware boot value. `commissioned` models NVRAM, so a
    # power cycle (`reboot`) rightly leaves it alone — but `reset` is the
    # test-isolation verb, and "scenario defaults" for it is false on every
    # built-in scenario. Left set, a node commissioned by one test keeps
    # tracking through the next one.
    node.commissioned = False
    # A booted node has heard no advertisement yet, so it holds no broadcast word.
    # The word otherwise reaches the firmware again on every poll, and with no
    # advertisement between a reset and the next test's first poll, that test
    # starts under the previous test's broadcast, in force as soon as the node
    # is commissioned.
    node.mcast_status = 0
    # Node-owned state the base class knows nothing about — a subclass's
    # firmware memory, for one. Writes that arrive over the mesh
    # never touch `_property_overrides`, so clearing it is not enough.
    node.reset_state()
    node._diff_snapshot.invalidate()
    # Tag-scan reset: drop any observations the firmware is holding so the next
    # poll won't re-ingest them into the gateway-side AssetTagRegistry. Without
    # this, a test calling resetAll() between cases sees the registry refill
    # from firmware state on the very next poll. The world-tags side is also
    # untracked here so registered names don't leak; tests that need named
    # tags re-register on demand via add_tag_observation.
    scanner = getattr(node, "_tag_scanner", None)
    if scanner is not None:
        macs = [t.mac for t in scanner.tags]
        scanner.clear_tags()
        for mac in macs:
            network.world_tags.drop_observation(mac, node.device_id)
    return {"success": True}


def _resolve_tag_arg(world_tags: WorldTagRegistry, tag: int | str, *, auto_register: bool) -> int:
    """Resolve a 'tag' arg (name or raw MAC) to a MAC integer.

    Accepts integers, ``0x``-prefixed hex strings, colon- or hyphen-formatted
    MACs (``AA:BB:CC:DD:EE:FF`` / ``AA-BB-CC-DD-EE-FF``), and registered
    names. ``auto_register=True`` registers the MAC if absent (used by the
    add_tag flow); ``False`` raises KeyError on missing names (used by
    remove/set flows).
    """
    if isinstance(tag, int):
        if auto_register:
            world_tags.register(tag)
        return tag
    if isinstance(tag, str):
        cleaned = tag.replace(":", "").replace("-", "")
        looks_like_mac = cleaned.lower().startswith("0x") or (
            len(cleaned) == 12 and all(c in "0123456789abcdefABCDEF" for c in cleaned)
        )
        if looks_like_mac:
            mac = int(cleaned, 16)
            if auto_register:
                world_tags.register(mac)
            return mac
    return world_tags.resolve(tag).mac  # raises KeyError if name unknown


def _require_scanner(node: MockNode, command: str) -> TagScanner:
    """Return node._tag_scanner; raise ValueError on non-scanning nodes."""
    scanner = getattr(node, "_tag_scanner", None)
    if scanner is None:
        raise ValueError(f"node '{node.device_id}' has no tag scanner (set tag_scanning=true to enable {command})")
    return scanner


def _cmd_reboot(node: MockNode, _args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    """Honest power cycle NOW (contrast with ``reset``, which is test hygiene).

    ``MockNode.reboot()`` does what real firmware does on power-up: non-NV
    writable props return to their features_desc boot values, NV props
    survive, uptime restarts. It does not restore scenario seeds and does not
    clear test instrumentation (received-writes ledger, property overrides).
    """
    node.reboot()
    return {"success": True}


def _cmd_add_tag_observation(node: MockNode, args: dict[str, Any], network: MockNetwork) -> dict[str, Any]:
    scanner = _require_scanner(node, "add_tag_observation")
    mac = _resolve_tag_arg(network.world_tags, args["tag"], auto_register=True)
    rssi = float(args["rssi"])
    # The command intent is "force this observation regardless of firmware
    # admission settings". Bypass both scan_en and rssi_thresh by temporarily
    # widening them. Without the rssi_thresh bypass, a test calling
    # set_tag_rssi_thresh(-100) followed by add_tag_observation(-80) silently
    # drops the observation once gateway Twin Wins re-issues the default -70
    # desired between calls. Both settings are restored in the finally block.
    previous_scan_en = scanner.scan_en
    previous_thresh = scanner.rssi_thresh
    scanner.scan_en = True
    scanner.rssi_thresh = -127  # firmware-min int8; weaker than any real RSSI
    try:
        scanner.add_tag(mac, rssi)
    finally:
        scanner.scan_en = previous_scan_en
        scanner.rssi_thresh = previous_thresh
    network.world_tags.record_observation(mac, node.device_id)
    return {"success": True, "mac": mac, "rssi": rssi}


def _cmd_remove_tag_observation(node: MockNode, args: dict[str, Any], network: MockNetwork) -> dict[str, Any]:
    scanner = _require_scanner(node, "remove_tag_observation")
    mac = _resolve_tag_arg(network.world_tags, args["tag"], auto_register=False)
    if not scanner.remove_tag(mac):
        raise KeyError(f"node '{node.device_id}' is not currently observing tag 0x{mac:X}")
    network.world_tags.drop_observation(mac, node.device_id)
    return {"success": True, "mac": mac}


def _cmd_set_tag_rssi(node: MockNode, args: dict[str, Any], network: MockNetwork) -> dict[str, Any]:
    scanner = _require_scanner(node, "set_tag_rssi")
    mac = _resolve_tag_arg(network.world_tags, args["tag"], auto_register=False)
    rssi = float(args["rssi"])
    if not scanner.set_tag_rssi(mac, rssi):
        raise KeyError(f"node '{node.device_id}' is not currently observing tag 0x{mac:X}")
    return {"success": True, "mac": mac, "rssi": rssi}


def _cmd_clear_tag_observations(node: MockNode, _args: dict[str, Any], network: MockNetwork) -> dict[str, Any]:
    scanner = _require_scanner(node, "clear_tag_observations")
    macs = [t.mac for t in scanner.tags]
    scanner.clear_tags()
    for mac in macs:
        network.world_tags.drop_observation(mac, node.device_id)
    return {"success": True, "cleared": len(macs)}


def _cmd_set_tag_scan_enabled(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    scanner = _require_scanner(node, "set_tag_scan_enabled")
    enabled = bool(args["enabled"])
    scanner.process_desired({"scan_en": enabled})
    return {"success": True, "scan_en": enabled}


def _cmd_set_tag_rssi_thresh(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    scanner = _require_scanner(node, "set_tag_rssi_thresh")
    rssi = int(args["rssi"])
    if rssi > 0:
        raise ValueError("rssi_thresh must be <= 0")
    scanner.process_desired({"rssi_thresh": rssi})
    return {"success": True, "rssi_thresh": rssi}


def _cmd_set_tag_timeout(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    scanner = _require_scanner(node, "set_tag_timeout")
    seconds = int(args["seconds"])
    if seconds < 0:
        raise ValueError("tag_timeout must be non-negative")
    scanner.process_desired({"tag_timeout": seconds})
    return {"success": True, "tag_timeout": seconds}


def _cmd_set_tag_scan_interval(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    scanner = _require_scanner(node, "set_tag_scan_interval")
    ms = int(args["ms"])
    if ms < 100:
        raise ValueError("scan_interval must be >= 100 ms (firmware floor)")
    scanner.process_desired({"scan_interval": ms})
    return {"success": True, "scan_interval": ms}


def _cmd_advance_tag_clock(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    scanner = _require_scanner(node, "advance_tag_clock")
    seconds = float(args["seconds"])
    if seconds < 0:
        raise ValueError("clock can only advance forward")
    scanner.tick(seconds)
    return {"success": True, "advanced_seconds": seconds}


def _cmd_trigger_tag_scan_fault(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    scanner = _require_scanner(node, "trigger_tag_scan_fault")
    active = bool(args["set"])
    scanner.set_scan_fault(active=active)  # kwarg-only API
    return {"success": True, "scan_fault": active}


def _cmd_set_link_quality(node: MockNode, args: dict[str, Any], _network: MockNetwork) -> dict[str, Any]:
    """Slow this node's link, make it lossy, or (no args) make it perfect again.

    The node keeps answering; only the trip is longer, or the answer is lost
    after the node has acted on the request, as on a real mesh.
    """
    loss, delay_s = _parse_link_quality(args)
    if not _apply_link_quality(node, loss, delay_s):
        return {"success": False, "error": _NO_LINK_KNOB}
    return {"success": True, **_link_quality_echo(loss, delay_s)}


_CommandHandler = Callable[[MockNode, dict[str, Any], "MockNetwork"], dict[str, Any]]

# Generic (product-agnostic) node command verbs — the core baseline. These act on
# any MockNode: connectivity (set_online), the pwr/node base data (set_battery,
# set_property, reset), and the tagctl asset-tag surface (every tag_* verb —
# tagctl is a core feature set, key 9). A demo mock fleet keeps exactly
# these.
_CORE_COMMAND_HANDLERS: dict[str, _CommandHandler] = {
    "set_online": _cmd_set_online,
    "set_battery": _cmd_set_battery,
    "set_property": _cmd_set_property,
    "set_env_reading": _cmd_set_env_reading,
    "set_app_alarm": _cmd_set_app_alarm,
    "drop_writes": _cmd_drop_writes,
    "restore_writes": _cmd_restore_writes,
    "set_link_quality": _cmd_set_link_quality,
    "reset": _cmd_reset,
    "reboot": _cmd_reboot,
    "add_tag_observation": _cmd_add_tag_observation,
    "remove_tag_observation": _cmd_remove_tag_observation,
    "set_tag_rssi": _cmd_set_tag_rssi,
    "clear_tag_observations": _cmd_clear_tag_observations,
    "set_tag_scan_enabled": _cmd_set_tag_scan_enabled,
    "set_tag_rssi_thresh": _cmd_set_tag_rssi_thresh,
    "set_tag_timeout": _cmd_set_tag_timeout,
    "set_tag_scan_interval": _cmd_set_tag_scan_interval,
    "advance_tag_clock": _cmd_advance_tag_clock,
    "trigger_tag_scan_fault": _cmd_trigger_tag_scan_fault,
}

# The effective per-node command registry ``send_command`` dispatches on: the
# core baseline, and the composed packs' verbs once ``NodeFactory.compose`` has
# run (``set_pack_command_handlers``).
_COMMAND_HANDLERS: dict[str, _CommandHandler] = dict(_CORE_COMMAND_HANDLERS)
_BASE_COMMAND_HANDLERS: dict[str, _CommandHandler] = dict(_COMMAND_HANDLERS)


def set_pack_command_handlers(verbs: Iterable[tuple[str, _CommandHandler]]) -> None:
    """Make the composed packs' node command verbs (``mock_verbs``) the ones beside the core's.

    Called by ``NodeFactory.compose`` for each product, so it replaces the
    previous product's verbs. A verb the core already dispatches may be
    declared only with the same handler.

    Raises:
        ValueError: a verb is declared with a handler other than the one it has.
    """
    effective = dict(_BASE_COMMAND_HANDLERS)
    for name, handler in verbs:
        known = effective.get(name)
        if known is not None and known is not handler:
            raise ValueError(f"mock verb {name!r} is declared with a handler other than the one it has")
        effective[name] = handler
    _COMMAND_HANDLERS.clear()
    _COMMAND_HANDLERS.update(effective)


def embedded_uvicorn_server(config: uvicorn.Config) -> uvicorn.Server:
    """Build a uvicorn server to run inside an event loop another server owns.

    uvicorn's ``serve()`` installs SIGINT and SIGTERM handlers on the running
    loop, replacing the host server's. Embedded in gateway-server, that turned
    a stop signal into "stop the control server" and left the gateway running
    until it was killed. The host owns the process's signals; this server is
    stopped by cancelling its task.
    """
    import uvicorn

    class _EmbeddedServer(uvicorn.Server):
        def install_signal_handlers(self) -> None:
            return

    return _EmbeddedServer(config)


_EMBEDDED_SERVER_STOP_S = 2.0


async def stop_embedded_server(server: uvicorn.Server, task: asyncio.Task[Any]) -> None:
    """Stop a server from ``embedded_uvicorn_server`` and wait for it to end.

    Cancelling ``serve()`` strands uvicorn's lifespan task waiting for a
    shutdown message. The event loop cancels it when the process exits, and
    uvicorn logs that as a failed shutdown with a traceback. Asking the server
    to exit delivers the message instead. A connection that will not close
    (a held-open request) gets the bounded wait, then a cancel.
    """
    server.should_exit = True
    _, pending = await asyncio.wait({task}, timeout=_EMBEDDED_SERVER_STOP_S)
    if pending:
        task.cancel()
        await asyncio.wait(pending)
    if not task.cancelled() and task.exception() is not None:
        log.warning("Control server stopped with an error: %r", task.exception())


class MockNetwork:
    """Orchestrates the mock network lifecycle.

    Handles:
    - Loading and starting scenarios
    - Node lifecycle management
    - Control plane integration
    - Graceful shutdown
    """

    # Interval at which the seed-refresh task re-applies a scenario's
    # `initial_observations`. Must stay below the firmware-default
    # tag_timeout (30 s) so seeded observations never age out while a
    # scenario is running. 5 s mirrors the gateway's normal poll cadence.
    SEED_REFRESH_INTERVAL_S = 5.0

    def __init__(self, default_scenario: str = "default"):
        """Initialize MockNetwork.

        Args:
            default_scenario: Name of scenario to load on start.
        """
        self.default_scenario = default_scenario
        self.registry = NodeRegistry()
        self.world_tags = WorldTagRegistry()
        # Fleet-wide objects the nodes share, by key (``shared``).
        self._shared: dict[str, Any] = {}
        self.loader = ScenarioLoader()
        self._current_scenario: ScenarioConfig | None = None
        self._coap_rpcs: list[CoAPRPC] = []
        self._udp_rpcs: list[UDP6RPC] = []
        # Monotonic base for in-memory node addresses: mock_node_addr(base + i)
        # gives each fleet a disjoint fd00 block, so a runtime swap never reuses a
        # departed fleet's address (which would alias onto its stale gateway
        # proxy). Never reset across scenarios — that monotonicity is the point.
        # Unused on the real-socket gw-mocknet path.
        self._node_addr_base = 0
        self._control_server: uvicorn.Server | None = None
        self._control_server_task: asyncio.Task[Any] | None = None
        self._seed_refresh_task: asyncio.Task[Any] | None = None
        # Pending auto-restore callback handle for fleet_offline(auto_restore_after_seconds).
        # Latest-call-wins: a new fleet_offline / fleet_online cancels any pending restore.
        self._fleet_restore_handle: asyncio.TimerHandle | None = None
        self._running = False

    @property
    def is_running(self) -> bool:
        """Check if the network is running."""
        return self._running

    def shared(self, key: str, factory: Callable[[], Any]) -> Any:
        """The fleet-wide object ``key``, which ``factory`` builds the first time a node asks.

        A node kind takes what it shares with the rest of the fleet here, in
        ``MockNode.join_network``: every node that asks for one key gets the
        one object, for as long as this network runs scenarios.
        """
        if key not in self._shared:
            self._shared[key] = factory()
        return self._shared[key]

    @property
    def current_scenario(self) -> ScenarioConfig | None:
        """Get the currently running scenario."""
        return self._current_scenario

    async def start(self, control_port: int = 8888) -> None:
        """Start the mock network.

        Args:
            control_port: Port for HTTP control server.
        """
        if self._running:
            log.warning("MockNetwork already running")
            return

        log.info(f"Starting MockNetwork with scenario: {self.default_scenario}")

        # Start control server (skip if control_port=0 — gateway uses in-process commands)
        if control_port > 0:
            from src.simulation.mock.control.server import create_control_app

            control_app = create_control_app(self)

            import uvicorn

            config = uvicorn.Config(
                control_app,
                host="0.0.0.0",  # noqa: S104
                port=control_port,
                log_level="warning",
            )
            self._control_server = embedded_uvicorn_server(config)
            self._control_server_task = asyncio.create_task(self._control_server.serve())
            log.info(f"Control server started on port {control_port}")
        else:
            log.info("Control server skipped (in-process mode)")

        try:
            await self.start_scenario(self.default_scenario)
        except Exception:
            # Startup failed — stop the control server so port 8888 is freed
            await self._stop_control_server()
            raise

        self._running = True
        log.info("MockNetwork started")

    async def _stop_control_server(self) -> None:
        server, task = self._control_server, self._control_server_task
        self._control_server = self._control_server_task = None
        if server is not None and task is not None:
            await stop_embedded_server(server, task)

    async def stop(self) -> None:
        """Stop the mock network gracefully."""
        if not self._running:
            return

        # Drop any pending fleet auto-restore so it can't fire after shutdown.
        self._cancel_fleet_restore()

        log.info("Stopping MockNetwork...")

        # Cancel seed-refresh first so it can't observe a half-stopped network.
        if self._seed_refresh_task is not None:
            self._seed_refresh_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._seed_refresh_task
            self._seed_refresh_task = None

        # Stop all nodes
        for node in self.registry.get_all():
            await node.shutdown()

        # Shutdown RPC instances
        for coap_rpc in self._coap_rpcs:
            await coap_rpc.shutdown()
        for udp_rpc in self._udp_rpcs:
            await udp_rpc.shutdown()

        self._coap_rpcs.clear()
        self._udp_rpcs.clear()
        self.registry.clear()

        await self._stop_control_server()

        self._current_scenario = None
        self._running = False
        log.info("MockNetwork stopped")

    async def start_scenario(self, name: str) -> None:
        """Start a scenario by name.

        Args:
            name: Scenario name.

        Raises:
            FileNotFoundError: If scenario not found.
        """
        # Stop current scenario if running
        if self._current_scenario:
            await self._stop_current_scenario()

        # Load scenario
        config = self.loader.load_scenario(name)
        log.info(f"Loading scenario: {config.name} ({config.get_total_node_count()} nodes)")

        # Set gateway interface for all nodes
        MockNode.gateway_interface = config.gateway_interface

        # Create nodes
        await self._create_nodes_from_scenario(config)

        self._current_scenario = config
        log.info(f"Scenario '{name}' started with {len(self.registry)} nodes")

        # Keep seeded observations alive past `tag_timeout`. Skip when the
        # scenario has no observations (no work to do) or when no event loop
        # is running (most pure unit tests construct a network without
        # `asyncio.run`); the test harness exercises the refresh logic
        # directly via `_refresh_seeded_observations`.
        if config.initial_observations:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
            if loop is not None:
                self._seed_refresh_task = loop.create_task(self._refresh_seeded_observations(config))

    async def stop_scenario(self) -> None:
        """Stop the current scenario."""
        if self._current_scenario:
            await self._stop_current_scenario()
            self._current_scenario = None
            log.info("Scenario stopped")

    async def _stop_current_scenario(self) -> None:
        """Stop all nodes in current scenario."""
        # Drop any pending fleet auto-restore so a stale timer can't fire
        # _fleet_online against the next scenario's freshly-built registry
        # (this path covers both stop_scenario and the reset/scenario-swap).
        self._cancel_fleet_restore()
        # Cancel the seed-refresh task before tearing down nodes so it can't
        # try to re-apply observations on a half-stopped registry.
        if self._seed_refresh_task is not None:
            self._seed_refresh_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._seed_refresh_task
            self._seed_refresh_task = None

        for node in self.registry.get_all():
            await node.shutdown()

        for coap_rpc in self._coap_rpcs:
            await coap_rpc.shutdown()
        for udp_rpc in self._udp_rpcs:
            await udp_rpc.shutdown()

        self._coap_rpcs.clear()
        self._udp_rpcs.clear()
        self.registry.clear()

    async def _refresh_seeded_observations(self, scenario: ScenarioConfig) -> None:
        """Periodically re-apply ``scenario.initial_observations`` so seeded
        BLE asset-tag observations don't age out while the scenario is running.

        ``TagScanner.tick`` evicts entries older than ``tag_timeout`` (30 s by
        default, firmware-faithful). Without periodic refresh, demo scenarios
        like ``default.yaml`` go silent on the asset-tag map after ~30 s — the
        seeded "static welder cart" disappears for the wrong reason.

        Refresh is idempotent: ``_apply_initial_observations`` calls
        ``add_tag``, which updates ``last_seen_seconds`` on existing slots
        (refreshing the entry) and re-inserts evicted ones. Manually-added
        observations (via ``add_tag_observation`` control command) keep their
        normal aging — only entries listed in ``initial_observations`` get
        topped up.
        """
        try:
            while True:
                await asyncio.sleep(self.SEED_REFRESH_INTERVAL_S)
                # Re-fetch the scenario each tick: a `start_scenario` swap
                # replaces `_current_scenario` but we cancel this task before
                # that happens, so reading from the captured `scenario` is
                # safe. Defensive lookup keeps the loop minimal.
                if self._current_scenario is not scenario:
                    return
                self._apply_initial_observations(scenario)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Seed-refresh task crashed; seeded observations will age out")

    def _seed_world_tags(self, scenario: ScenarioConfig) -> None:
        """Register every entry in scenario.world_tags into the registry.

        Idempotent — register() updates name when it differs.
        """
        for tag_cfg in scenario.world_tags:
            self.world_tags.register(tag_cfg.mac, name=tag_cfg.name)

    def _apply_initial_observations(self, scenario: ScenarioConfig) -> None:
        """Apply scenario.initial_observations to each node's TagScanner.

        Auto-registers raw-MAC tags into the world registry so cascade
        unregister can find them later. Records each observation in the
        registry so observers() returns the right node IDs.

        Toggles scan_en True around add_tag and restores it afterward so
        the firmware-default scan_en=False is preserved while still
        allowing the seed to populate the scanner. add_tag silently
        drops observations when scan_en=False (firmware-faithful), and
        scenario authors who set initial_observations clearly want the
        scanner pre-populated regardless of the production scan_en
        default.
        """
        for device_id, observations in scenario.initial_observations.items():
            node = self.registry.get(device_id)
            if node is None:
                # Loader validation should catch this, but guard anyway
                # so a runtime add_node + apply doesn't silently no-op.
                raise ScenarioError(f"node '{device_id}' not found in registry")
            scanner = getattr(node, "_tag_scanner", None)
            if scanner is None:
                raise ScenarioError(f"node '{device_id}' has tag_scanning=false but has observations")
            previous_scan_en = scanner.scan_en
            scanner.scan_en = True
            try:
                for obs in observations:
                    # Resolve tag identifier: name -> MAC, or auto-register raw MAC.
                    if isinstance(obs.tag, int):
                        self.world_tags.register(obs.tag)  # idempotent
                        mac = obs.tag
                    else:
                        mac = self.world_tags.resolve(obs.tag).mac
                    scanner.add_tag(mac, obs.rssi)
                    self.world_tags.record_observation(mac, device_id)
            finally:
                scanner.scan_en = previous_scan_en

    async def _create_nodes_from_scenario(self, config: ScenarioConfig) -> None:
        """Create all nodes defined in a scenario.

        Each node gets its own UDP RPC instance to avoid handler collision.

        Args:
            config: Scenario configuration.
        """
        self._seed_world_tags(config)
        try:
            from src.mesh.transport_factory import coap_transport, udp6_transport

            # Ask the factory rather than importing the classes directly. A dev
            # or test entry point installs in-memory stand-ins before startup;
            # binding the real classes here made that override invisible, so the
            # mock fleet always took the real-socket path and every checkout
            # contended for the same hardcoded loopback port base.
            coap_cls = coap_transport()
            udp6_cls = udp6_transport()
        except ImportError:
            log.exception("Cannot import CoAP/UDP RPC - running without network")
            # Create nodes without RPC for testing
            for node_config in config.nodes:
                nodes = NodeFactory.create_nodes_from_config(node_config)
                for node in nodes:
                    self.registry.add(node)
            self._apply_initial_observations(config)
            return

        total_nodes = config.get_total_node_count()
        log.info(f"Creating {total_nodes} nodes...")

        # Address each node like real hardware: its own loopback address on the
        # single CoAP port 5683. On the in-memory bus (the mock-mesh gateway and
        # the test suite) the address is just a routing key, so the gateway routes by
        # registration address with no name->port guessing and no OS loopback
        # provisioning. The standalone real-socket gw-mocknet path
        # can't bind hundreds of distinct loopback addresses without provisioning,
        # so it keeps unique ports on ::1 — it only hosts nodes for its HTTP
        # control plane (no gateway polls it), so port-multiplexing is harmless there.
        in_memory = getattr(coap_cls, "_IN_MEMORY", False)
        fleet_index = 0
        for node_config in config.nodes:
            for i in range(node_config.count):
                if in_memory:
                    node_addr = mock_node_addr(self._node_addr_base + fleet_index)
                    coap_bind = (node_addr, COAP_PORT)
                    udp_bind = (node_addr, config.udp_port)
                else:
                    coap_bind = ("::1", config.coap_port_base + fleet_index)
                    udp_bind = ("::", config.udp_port)

                # Create CoAP RPC for this node
                coap_rpc = await coap_cls.create_server(bind=coap_bind)
                self._coap_rpcs.append(coap_rpc)

                # Create separate UDP RPC for each node (like simple_mock_net) so
                # each node's handler is independently registered AND — on the
                # in-memory bus — registers from the node's own address.
                udp_rpc = await udp6_cls.create_server(
                    bind=udp_bind,
                    reuse_addr=True,
                    interface=config.gateway_interface,
                    multicast_group=ALL_NODES,
                )
                self._udp_rpcs.append(udp_rpc)

                # Generate the device ID
                if node_config.device_id and node_config.count == 1:
                    device_id = node_config.device_id
                else:
                    if "tst_node" in node_config.id_pattern:
                        device_id = node_config.id_pattern.format(i=fleet_index + 1)
                    else:
                        device_id = node_config.id_pattern.format(i=i)

                # Create node with its own UDP RPC
                node = NodeFactory.create_node(
                    device_id=device_id,
                    template=node_config.template,
                    config=node_config.config,
                    coap_rpc=coap_rpc,
                    udp_rpc=udp_rpc,
                )
                # Let the node take what it shares with the rest of the fleet.
                node.join_network(self)
                # Apply scenario-declared sparse-delta opt-ins (no-op when empty).
                NodeFactory.apply_emit_sparse(node, node_config)
                self.registry.add(node)

                fleet_index += 1

        log.info(f"Created {fleet_index} nodes")
        # Advance the address cursor so the NEXT scenario (a runtime fleet swap)
        # binds a fresh fd00 block instead of reusing this fleet's addresses —
        # otherwise a swapped-in node aliases onto a departed node's stale gateway
        # proxy. Paired with the unregister-on-shutdown in _stop_current_scenario,
        # which silences this fleet's old endpoints.
        self._node_addr_base += fleet_index
        self._apply_initial_observations(config)

    def get_status(self) -> dict[str, Any]:
        """Get current network status.

        Returns:
            Status dictionary.
        """
        stats = self.registry.get_statistics()
        return {
            "running": self._running,
            "scenario": self._current_scenario.name if self._current_scenario else None,
            "node_count": stats["total"],
            "online_count": stats["online"],
            "offline_count": stats["offline"],
            "nodes_by_type": stats.get("by_type", {}),
        }

    def get_node(self, device_id: str) -> MockNode | None:
        """Get a node by ID.

        Args:
            device_id: Device identifier.

        Returns:
            Node or None if not found.
        """
        return self.registry.get(device_id)

    async def send_command(self, device_id: str, command: str, args: dict[str, Any]) -> dict[str, Any]:
        """Send a command to a node.

        Args:
            device_id: Target device ID.
            command: Command name.
            args: Command arguments.

        Returns:
            Command result.

        Raises:
            ValueError: If node not found or command invalid.
        """
        node = self.registry.get(device_id)
        if not node:
            raise ValueError(f"Node '{device_id}' not found")

        handler = _COMMAND_HANDLERS.get(command)
        if handler is None:
            valid = sorted(_COMMAND_HANDLERS.keys())
            raise ValueError(f"Unknown command: {command!r}. Valid: {valid}")
        return handler(node, args, self)

    async def send_fleet_command(self, command: str, args: dict[str, Any]) -> dict[str, Any]:
        """Dispatch a fleet-wide control verb against every registered node.

        Unlike :meth:`send_command`, this operates on the whole registry rather
        than a single node, so it has no ``device_id`` parameter.

        Supported commands:
          - ``fleet_offline``: set every node offline. Optional arg
            ``auto_restore_after_seconds`` (number) schedules a deferred
            ``fleet_online`` via the running event loop. Latest-call-wins:
            any previously pending restore is cancelled first.
          - ``fleet_online``: set every node online (also cancels any pending
            auto-restore).

        Returns:
            Result dict with ``success``, ``command``, ``affected`` (node count),
            and — for a scheduled restore — ``auto_restore_after_seconds``.

        Raises:
            ValueError: If the command name is not a known fleet verb.
        """
        handler = _FLEET_COMMAND_HANDLERS.get(command)
        if handler is None:
            valid = sorted(_FLEET_COMMAND_HANDLERS.keys())
            raise ValueError(f"Unknown fleet command: {command!r}. Valid: {valid}")

        # Any explicit fleet transition cancels a pending auto-restore so a
        # stale callback can never flip nodes after a newer command.
        self._cancel_fleet_restore()

        result = handler(self, args)

        if command == "fleet_offline":
            delay = args.get("auto_restore_after_seconds")
            if delay is not None:
                try:
                    delay_seconds = float(delay)
                except (TypeError, ValueError) as e:
                    raise ValueError(f"auto_restore_after_seconds must be a number, got {delay!r}") from e
                self._schedule_fleet_restore(delay_seconds)
                result["auto_restore_after_seconds"] = delay_seconds

        return result

    def _schedule_fleet_restore(self, delay_seconds: float) -> None:
        """Schedule a deferred fleet_online on the running loop.

        Cancels any prior pending restore first (latest-call-wins). No-op
        scheduling when no event loop is running (pure unit-test construction);
        callers that need the deferred behaviour run under asyncio.

        The delay is clamped to a non-negative floor: ``loop.call_later`` with a
        negative delay fires on the next loop iteration, which would instantly
        undo the fleet_offline. A negative request therefore restores ASAP
        rather than never going offline at all.
        """
        self._cancel_fleet_restore()
        delay_seconds = max(0.0, delay_seconds)
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            log.warning("No running loop; fleet auto-restore not scheduled")
            return
        self._fleet_restore_handle = loop.call_later(delay_seconds, self._fleet_restore_fire)

    def _fleet_restore_fire(self) -> None:
        """Timer callback: bring the fleet back online and clear the handle."""
        self._fleet_restore_handle = None
        _fleet_online(self, {})

    def _cancel_fleet_restore(self) -> None:
        """Cancel any pending auto-restore callback. Idempotent."""
        if self._fleet_restore_handle is not None:
            self._fleet_restore_handle.cancel()
            self._fleet_restore_handle = None

    def list_scenarios(self) -> list[dict[str, Any]]:
        """List available scenarios.

        Returns:
            List of scenario info dictionaries.
        """
        items = self.loader.list_scenarios()
        return [
            {
                "name": item.name,
                "description": item.description,
                "node_count": item.node_count,
                "source": item.source,
                "active": item.name == (self._current_scenario.name if self._current_scenario else None),
            }
            for item in items
        ]
