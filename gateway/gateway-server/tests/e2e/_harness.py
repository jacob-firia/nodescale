# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""E2EHarness — stateful object orchestrating the E2E test lifecycle.

Holds persistent state (mock node bus, mock nodes, SQLite engine, optional
TestClock) that survives `restart_gateway()`, and a current LifespanRunner
whose state gets replaced on every boot.

Used via the `harness` fixture in conftest.py.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import tempfile
from pathlib import Path
from types import EllipsisType
from typing import TYPE_CHECKING, Any, ClassVar

from tests.e2e._lifespan_runner import LifespanRunner
from tests.e2e._node_handle import NodeHandle

from src.core.shared import clock
from src.core.shared.clock import TestClock, reset_clock, set_clock, sleep
from src.infrastructure.config.settings import reset_settings
from src.infrastructure.database import reset_database
from src.simulation.mock.behaviors.tag_scanner import TagScanner
from src.simulation.mock.behaviors.world_tags import WorldTagRegistry
from src.simulation.mock.mesh_bus import (
    InMemoryMeshBus,
    MockCoAPRPC,
    MockUDP6RPC,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastapi import FastAPI
    from httpx import AsyncClient

    from src.mesh.gateway import MeshGateway
    from src.simulation.mock.core.base_node import MockNode

# Maximum wait for nodes to register after advertisement (seconds)
_REGISTRATION_TIMEOUT = 10.0
_REGISTRATION_POLL_INTERVAL = 0.3

#: The site location the harness boots with, stored through the same startup
#: path the local launcher uses. A gateway with no location fetches nothing
#: for the site, so without one every test of site data would start with none.
#: A test about an unset location opts out with ``{"location": None}``.
#:
#: Synthetic: a round-number point in the open North Atlantic, far from any
#: coast or site, so no capture or log made with the harness names a real
#: place. A product whose tests expect a location of its own sets
#: ``E2EHarness.default_location``.
DEFAULT_SITE_LOCATION: tuple[float, float] = (40.0, -40.0)

#: Accounts written to the users file when the harness runs with login on.
#: An admin (owner), a plain user (no role: reads as operator) and a viewer,
#: so a test can prove each side of a permission rule. The password is shared;
#: it guards nothing outside a test.
AUTH_PASSWORD = "e2e-password"  # noqa: S105 — test-only credential
AUTH_USERS: dict[str, dict[str, object]] = {
    "admin": {"is_admin": True},
    "operator": {"is_admin": False},
    "viewer": {"is_admin": False, "role": "viewer"},
}

#: ``auth=UNCLAIMED`` boots with login on and an empty users folder: a new
#: gateway, which has no user until its first owner claims it with a setup
#: code from ``gw-setup-code new`` (``new_setup_code()``).
UNCLAIMED = "unclaimed"


class E2EHarness:
    """Test harness orchestrating gateway-server boot, restart, and shutdown.

    Accessors: client, gateway, nodes, app, advertise(), poll(), node(),
    plus lifecycle methods such as restart_gateway.
    """

    #: What ``node()`` wraps each mock node in. A product whose packs add node
    #: kinds names a ``NodeHandle`` subclass carrying their verbs.
    node_handle_class: ClassVar[type[NodeHandle]] = NodeHandle

    #: The site location a harness boots with when its caller names none
    #: (``location=...``, the default). ``None`` boots with no location.
    default_location: ClassVar[tuple[float, float] | None] = DEFAULT_SITE_LOCATION

    def __init__(
        self,
        *,
        use_test_clock: bool = False,
        scenario: str = "demo_default",
        auth: bool | str = False,
        real_firmware_library: bool = False,
        location: tuple[float, float] | EllipsisType | None = ...,
        app_factory: Callable[[], FastAPI],
    ) -> None:
        # Persistent state (created in start(), preserved across restart_gateway())
        self._coap_rpcs: list[Any] = []
        self._udp_rpcs: list[Any] = []
        # Monotonic base for in-memory node addresses, advanced on every
        # swap_to_nodes() so each fleet occupies a disjoint fd00 block and a
        # swapped-in node never aliases onto a departed proxy.
        self._node_addr_base = 0
        self._nodes: dict[str, MockNode] = {}
        self._original_env: dict[str, str | None] = {}
        self._handles: dict[str, NodeHandle] = {}
        self._scenario = scenario
        self.world_tags: WorldTagRegistry = WorldTagRegistry()

        # Optional TestClock — opt-in via fixture parameter. When set, the
        # clock is installed globally in start() and survives restart_gateway().
        # `auto_advance_sleep=False` keeps the clock under explicit test
        # control: app-side `await sleep(...)` calls yield + are instant but
        # do NOT advance time. Tests advance time explicitly via advance_time().
        # This keeps `now()` stable across restart_gateway(), where many
        # background tasks would otherwise cycle through `sleep()` and
        # silently advance the wall clock.
        self._use_test_clock = use_test_clock
        self._test_clock: TestClock | None = TestClock() if use_test_clock else None

        # Session state (created in _boot(), replaced on restart_gateway())
        self._runner: LifespanRunner | None = None

        # Login on or off. Off (the default) serves every request as an admin
        # ``dev`` user, which proves nothing about who may do what; on runs the
        # real AuthMiddleware against a users file the harness writes, and a
        # test signs in with ``login()``.
        # ``UNCLAIMED`` is login on with no users file at all.
        self._auth = bool(auth)
        self._unclaimed = auth == UNCLAIMED
        self._auth_dir: Path | None = None

        # The firmware library: the in-memory fakes (the default), or the real
        # provider over this run's own library folder, where an upload lands
        # and is then listed and rolled out from as on a gateway.
        self._real_firmware_library = real_firmware_library

        # Files the app keeps outside its database (the firmware rollout
        # settings), in a folder of this run's own: never the developer's
        # working copy, and kept across restart_gateway() like a data volume.
        self._state_dir: Path | None = None

        # The site location stored at first boot, or None to boot a gateway
        # whose location was never set. ``...`` takes the class's default.
        self._location = type(self).default_location if isinstance(location, EllipsisType) else location

        # The product's app builder, called on every boot (restarts included);
        # see LifespanRunner.
        self._app_factory = app_factory

        # Lifecycle flag — set when start() succeeds, cleared on shutdown()
        self._started = False

    # ─────────────────────────────────────────────────────────────────
    # Lifecycle
    # ─────────────────────────────────────────────────────────────────

    async def start(self) -> None:
        """Boot for the first time. Creates persistent state then boots."""
        if self._started:
            raise RuntimeError("E2EHarness.start() called twice; use restart_gateway()")

        try:
            # 1. Clean slate
            InMemoryMeshBus.reset()
            reset_settings()
            reset_database()

            # 2. Create mock nodes BEFORE app boot — they register on the bus.
            from tests.e2e.conftest import _ENV_OVERRIDES, _create_mock_nodes, _set_env

            nodes, coap_rpcs, udp_rpcs, _node_count = await _create_mock_nodes(scenario=self._scenario)
            self._nodes = {node.device_id: node for node in nodes}
            self._coap_rpcs = coap_rpcs
            self._udp_rpcs = udp_rpcs
            # Next fleet (a later swap_to_nodes) starts after this block's addresses.
            self._node_addr_base = len(nodes)

            # 3. Env vars + settings reset. One _set_env call over the merged
            #    overrides, so the saved originals are the process's own values
            #    and not the defaults this harness wrote a line earlier.
            self._original_env = _set_env(
                {
                    **_ENV_OVERRIDES,
                    **self._state_env_overrides(),
                    **self._auth_env_overrides(),
                    **self._location_env_overrides(),
                }
            )
            reset_settings()

            # 4. Ensure uploads/ directory exists
            Path("uploads").mkdir(parents=True, exist_ok=True)

            # 5. If TestClock is opted in, install it into the global clock
            #    BEFORE app boot so all clock.now() / clock.sleep() calls in
            #    application code resolve through the controlled clock.
            if self._test_clock is not None:
                set_clock(self._test_clock)

            # 6. First boot
            await self._boot()
        except BaseException:
            # Partial state may have been created — let shutdown() clean it up.
            # shutdown() is idempotent over the empty collections produced by
            # the early-return paths.
            await self.shutdown()
            raise

        self._started = True

    async def shutdown(self) -> None:
        """Final teardown. Idempotent and exception-safe across resources.

        Order is load-bearing: runner shutdown → node shutdown →
        env restore → DB reset → bus reset. Each step is wrapped in
        ``contextlib.suppress(BaseException)`` so a failure in one
        resource doesn't block teardown of the rest.
        """
        from tests.e2e.conftest import _restore_env

        # Collected rather than suppressed: every step below still runs even if
        # an earlier one fails, but the first failure is re-raised at the end so
        # a broken teardown reaches pytest as an error instead of vanishing. The
        # runner's failure is the one that matters most — it is what a service
        # ignoring its shutdown looks like from here — so it is captured first.
        failures: list[BaseException] = []

        # If start() partially succeeded, _runner may exist; tear it down.
        if self._runner is not None:
            try:
                await self._runner.shutdown()
            except BaseException as exc:  # noqa: BLE001 — re-raised below
                failures.append(exc)
            self._runner = None

        # Persistent teardown
        for rpc in self._coap_rpcs + self._udp_rpcs:
            with contextlib.suppress(BaseException):
                await rpc.shutdown()
        self._coap_rpcs = []
        self._udp_rpcs = []

        for node in self._nodes.values():
            with contextlib.suppress(BaseException):
                await node.shutdown()
        self._nodes = {}
        self._handles = {}

        if self._original_env:
            with contextlib.suppress(BaseException):
                _restore_env(self._original_env)
            self._original_env = {}

        self._remove_run_folders()

        # Reset the global clock to the SystemClock default
        if self._test_clock is not None:
            with contextlib.suppress(BaseException):
                reset_clock()
            self._test_clock = None

        with contextlib.suppress(BaseException):
            reset_settings()
        with contextlib.suppress(BaseException):
            reset_database()
        with contextlib.suppress(BaseException):
            InMemoryMeshBus.reset()

        self._started = False

        if failures:
            raise failures[0]

    async def restart_gateway(self) -> None:
        """Tear down the running app + lifespan and rebuild a fresh one.

        Persistent state (mock nodes, bus, DB, captured env) survives.
        Session state (FastAPI app, lifespan, httpx client, gateway) is
        replaced with new instances.

        After this call, any references the test captured into local
        variables (gw = harness.gateway) are stale. Always read through
        harness.<x> properties to get the current instance.
        """
        if not self._started:
            raise RuntimeError("restart_gateway() called before start()")

        runner, self._runner = self._runner, None
        if runner is not None:
            with contextlib.suppress(BaseException):
                await runner.shutdown()

        await self._boot()

    async def swap_to_nodes(self, scenario: str) -> None:
        """Tear down the current mock fleet and stand up ``scenario``'s fleet in place.

        The harness analogue of a runtime fleet swap — it mirrors
        ``MockNetwork.start_scenario`` / ``_stop_current_scenario``
        (``src/simulation/mock/network.py``) on the harness's own persistent node
        state, while the gateway, app, DB, and bus keep running.

        The teardown genuinely severs the departing fleet: each
        ``rpc.shutdown()`` now unregisters its endpoint from ``InMemoryMeshBus``,
        so the old addresses go silent — a later poll to them misses and the
        gateway marks those proxies offline, exactly as departed hardware would.
        The new fleet is then built on a **fresh** ``fd00`` block via ``base_index``,
        so it can never rebind a departed node's address and alias onto its
        still-registered gateway proxy.

        We deliberately do **not** reset ``InMemoryMeshBus`` or clear
        ``gateway.registered_nodes``: the departed proxies are left in place but are
        now harmless (silent + offline), matching production's "stale proxies are
        intentionally left" stance. The post-advertise wait therefore keys on the
        NEW node ids — a plain count check is wrong, because the never-cleared
        ``registered_nodes`` still holds the old fleet's (now offline) proxies.
        """
        if not self._started:
            raise RuntimeError("swap_to_nodes() called before start()")

        from tests.e2e.conftest import _create_mock_nodes

        # 1. Tear down the running fleet the way the production swap does (node
        #    first, then its RPC servers). rpc.shutdown() now unregisters the bus
        #    endpoint, so the departing fleet's addresses go silent.
        for node in self._nodes.values():
            with contextlib.suppress(BaseException):
                await node.shutdown()
        for rpc in self._coap_rpcs + self._udp_rpcs:
            with contextlib.suppress(BaseException):
                await rpc.shutdown()

        # 2. Build the new fleet on a fresh address block so it never reuses a
        #    departed node's fd00 address (which would alias onto its stale proxy).
        nodes, coap_rpcs, udp_rpcs, _count = await _create_mock_nodes(
            scenario=scenario, base_index=self._node_addr_base
        )
        self._node_addr_base += len(nodes)
        self._nodes = {node.device_id: node for node in nodes}
        self._coap_rpcs = coap_rpcs
        self._udp_rpcs = udp_rpcs
        self._handles = {}
        self._scenario = scenario

        # 3. Advertise once and wait for the NEW fleet to register. Key on the new
        #    node ids — registered_nodes still holds the old (now offline) proxies,
        #    so a count comparison (as in advertise()) would short-circuit.
        await self.gateway.advertise_once()
        new_ids = set(self._nodes.keys())
        elapsed = 0.0
        while not new_ids <= set(self.gateway.registered_nodes.keys()):
            if elapsed >= _REGISTRATION_TIMEOUT:
                break
            await clock.sleep(_REGISTRATION_POLL_INTERVAL)
            elapsed += _REGISTRATION_POLL_INTERVAL

    # ─────────────────────────────────────────────────────────────────
    # Login
    # ─────────────────────────────────────────────────────────────────

    def _remove_run_folders(self) -> None:
        """Delete the users file and settings folders this run wrote."""
        for folder in (self._auth_dir, self._state_dir):
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)
        self._auth_dir = self._state_dir = None

    def _state_env_overrides(self) -> dict[str, str]:
        """Point the app's settings files, firmware library and users file into a folder this run owns.

        The users file is there, never written, even with login off: the setup
        routes report whether the gateway has an owner, so a run must not read
        the ``users.json`` of the folder it was started from. With login on,
        ``_auth_env_overrides`` names its own.
        """
        self._state_dir = Path(tempfile.mkdtemp(prefix="e2e-state-"))
        return {
            "FIRMWARE_SETTINGS_PATH": str(self._state_dir / "firmware_settings.json"),
            "CONNECTOR_SETTINGS_PATH": str(self._state_dir / "connector.json"),
            "FIRMWARE_TFTP_ROOT": str(self._state_dir / "library"),
            **({"DEV_USE_MOCK_FIRMWARE": "false"} if self._real_firmware_library else {}),
            "AUTH_USERS_FILE": str(self._state_dir / "users.json"),
        }

    def _auth_env_overrides(self) -> dict[str, str]:
        """Env that turns login on, with a users file written for this run.

        Empty when login is off.
        """
        if not self._auth:
            return {}
        from passlib.hash import argon2

        self._auth_dir = Path(tempfile.mkdtemp(prefix="e2e-auth-"))
        users_file = self._auth_dir / "users.json"
        if not self._unclaimed:
            users = {name: {"hash": argon2.hash(AUTH_PASSWORD), **record} for name, record in AUTH_USERS.items()}
            users_file.write_text(json.dumps(users), encoding="utf-8")
        return {
            "DEV_DISABLE_AUTH": "false",
            "AUTH_USERS_FILE": str(users_file),
        }

    def _location_env_overrides(self) -> dict[str, str]:
        """Env that stores the harness's site location at first boot.

        With no location the keys are still set — empty — so a value in the
        process environment cannot store one behind the test's back.
        """
        if self._location is None:
            return {"DEV_SEED_SITE_LAT": "", "DEV_SEED_SITE_LNG": ""}
        lat, lng = self._location
        return {"DEV_SEED_SITE_LAT": str(lat), "DEV_SEED_SITE_LNG": str(lng)}

    @property
    def users_file(self) -> Path:
        """The users file the gateway reads, as ``gw-usermgr`` and ``gw-setup-code`` would be pointed at."""
        if self._auth_dir is None:
            raise RuntimeError("users_file needs login on")
        return self._auth_dir / "users.json"

    def new_setup_code(self) -> str:
        """A new setup code, as the person with the box gets one: ``gw-setup-code new``'s output.

        It replaces any earlier code. The gateway never logs one.
        """
        from src.cli.auth import setup_code as gw_setup_code

        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            status = gw_setup_code.main(["--users-file", str(self.users_file), "new"])
        if status != 0:
            raise AssertionError(f"gw-setup-code new exited {status}")
        return out.getvalue().strip()

    def set_role(self, username: str, role: str) -> None:
        """Change a harness user's role in the users file, as ``gw-usermgr set-role`` does on a gateway.

        The running server reads the change from the user's next request.
        """
        from src.cli.auth.usermgr import UserManager
        from src.core.auth.roles import Role

        if not self._auth:
            raise RuntimeError("set_role() needs login on")
        UserManager(self._auth_dir / "users.json").set_role(username, Role(role))

    async def login(self, username: str = "admin") -> None:
        """Sign in through the real login route; the client keeps the cookie.

        Only meaningful with login on — with it off every request is already
        an admin, and signing in would hide that from the reader of the test.
        """
        if not self._auth:
            raise RuntimeError(
                "login() needs login on. Opt in via "
                "@pytest.mark.parametrize('harness', [{'auth': True}], indirect=True)"
            )
        resp = await self.client.post("/api/v1/auth/login", json={"username": username, "password": AUTH_PASSWORD})
        assert resp.status_code == 200, f"login as {username!r} failed: {resp.status_code} {resp.text}"

    # ─────────────────────────────────────────────────────────────────
    # Internal boot helper (used by start() and restart_gateway())
    # ─────────────────────────────────────────────────────────────────

    async def _boot(self) -> None:
        """Construct a LifespanRunner and run boot()."""
        runner = LifespanRunner(
            transport_patches=[
                ("src.mesh.transport_factory._coap_override", MockCoAPRPC),
                ("src.mesh.transport_factory._udp6_override", MockUDP6RPC),
            ],
            app_factory=self._app_factory,
        )
        self._runner = runner
        try:
            await runner.boot()
        except BaseException:
            # If boot raises, drop the runner so accessors raise clean errors.
            self._runner = None
            raise

    # ─────────────────────────────────────────────────────────────────
    # Mesh API (unchanged from previous dataclass)
    # ─────────────────────────────────────────────────────────────────

    async def advertise(self) -> None:
        """Send one advertisement and wait for mock nodes to register."""
        await self.gateway.advertise_once()

        elapsed = 0.0
        while len(self.gateway.registered_nodes) < self.node_count:
            if elapsed >= _REGISTRATION_TIMEOUT:
                break
            await clock.sleep(_REGISTRATION_POLL_INTERVAL)
            elapsed += _REGISTRATION_POLL_INTERVAL

    async def write_property(self, node_id: str, dotted: str, value: Any) -> int:
        """Request a property change the way an operator does, and report the status.

        ``dotted`` is ``"featureSet.prop"``. The write goes through the real
        HTTP surface rather than straight into the node, so the gateway's sync
        machinery — desired state, retry, twin reconciliation — is what a test
        is actually exercising.

        Returns the status code instead of asserting 200: a chaos scenario
        injects a fault and then asserts the *fleet recovers*, and a rejected
        write is itself a legitimate thing to survive. A test that needs the
        write to land should assert on the returned code.
        """
        feature_set, _, prop = dotted.partition(".")
        if not prop:
            msg = f"expected 'featureSet.prop', got {dotted!r}"
            raise ValueError(msg)
        resp = await self.client.put(
            f"/api/v1/nodes/{node_id}/properties",
            json={
                "properties": {feature_set: {prop: value}},
                "sourceKind": "operator",
                "sourceSubsystem": "operator.device_control",
            },
        )
        return resp.status_code

    async def poll(self) -> None:
        """Execute one poll cycle — data flows through the full ingestion pipeline."""
        await self.gateway.poll_all_once()

    # ─────────────────────────────────────────────────────────────────
    # Convergence verbs
    #
    # Every convergence scenario is some composition of "the device went quiet",
    # "it came back", "the gateway restarted", and "did the value converge?".
    # Before these verbs each test re-implemented those moves inline, which
    # made the poll counts a per-file guess and (for restart) silently
    # exercised the wrong code branch. They live here so a scenario reads as
    # the sentence it is.
    # ─────────────────────────────────────────────────────────────────

    def node_status(self, device_id: str) -> Any:
        """The gateway's current opinion of a node (``ConnectionStatus``), or None.

        None means the gateway has no proxy for this node at all — it never
        registered, or a restart emptied the registry. That is a genuinely
        different state from OFFLINE (registered, not answering), and the
        convergence verbs below report the difference rather than collapsing
        both into "not online".
        """
        proxy = self.gateway.registered_nodes.get(device_id)
        return None if proxy is None else proxy.status

    def last_poll_successful_for(self, device_id: str) -> bool:
        """Did this node's most recent poll succeed?

        Deliberately *not* ``node_status(device_id) == ConnectionStatus.ONLINE``. The
        status carries offline-detection debounce — a node is only marked
        OFFLINE after ``max_failed_polls`` consecutive failures (default 3) —
        so a node whose last two polls both failed is still ONLINE. A scenario
        asserting "the fleet recovered" needs the strict reading, because the
        debounced one passes while the node is demonstrably not answering.

        ``failed_polls`` is the consecutive-failure counter: every successful
        response resets it to zero and every failure increments it, so zero
        means the latest outcome was a success. ``response_count > 0`` rules
        out the never-polled case — "not yet polled" is not "polled
        successfully", and treating it as success is how an assertion that
        runs before any poll silently passes.

        False when the gateway holds no proxy for the node at all: a node the
        registry has forgotten is not one that is polling well.
        """
        proxy = self.gateway.registered_nodes.get(device_id)
        if proxy is None:
            return False
        return proxy.response_count > 0 and proxy.failed_polls == 0

    async def poll_through(self, seconds: float, *, cycles: int = 3) -> int:
        """Advance the clock across ``seconds`` while actually polling.

        Returns the number of failed polls observed across the window.

        ``advance_time`` moves the clock and nothing else — the harness runs no
        background poll loop, so a scenario that only advances time never lets
        the gateway see the fault it just injected, and its recovery assertion
        passes on a fleet that was never disturbed. This verb spreads the
        window over ``cycles`` real poll cycles so both the outage and the
        recovery are observed.

        The returned count is what a scenario asserts on to prove its fault
        landed. Without it, a fault that silently failed to apply is
        indistinguishable from one the fleet shrugged off.
        """
        step = seconds / cycles
        failures = 0
        for _ in range(cycles):
            self.advance_time(step)
            before = {device_id: proxy.failed_polls for device_id, proxy in self.gateway.registered_nodes.items()}
            await self.poll()
            for device_id, proxy in self.gateway.registered_nodes.items():
                delta = proxy.failed_polls - before.get(device_id, 0)
                if delta > 0:
                    failures += delta
        return failures

    async def drive_offline(self, device_id: str, *, max_polls: int = 6) -> None:
        """Silence a node and poll until the gateway agrees it is OFFLINE.

        Silencing the mock only stops it answering; the gateway still believes
        the node is ONLINE until ``max_failed_polls`` (3) consecutive polls have
        missed it. A bare ``for _ in range(4)`` would guess at a production
        constant; this loop watches for the transition and stops on it, so the
        verb stays correct if the budget changes.

        Raises AssertionError with the observed status if the node has not gone
        OFFLINE within ``max_polls`` cycles.
        """
        from src.mesh.feature_data import ConnectionStatus

        self.node(device_id).offline()
        for _ in range(max_polls):
            await self.poll()
            if self.node_status(device_id) is ConnectionStatus.OFFLINE:
                return

        observed = self.node_status(device_id)
        raise AssertionError(
            f"drive_offline({device_id!r}) — gateway still reports "
            f"{'no registered proxy' if observed is None else observed} after {max_polls} polls "
            f"(expected {ConnectionStatus.OFFLINE}). max_failed_polls="
            f"{[sweep.tuning['max_failed_polls'] for sweep in self.gateway.sweeps.values()]!r}."
        )

    async def drive_online(self, device_id: str, *, max_polls: int = 4, clear_backoff: bool = True) -> None:
        """Un-silence a node and poll until the gateway agrees it is ONLINE.

        ``clear_backoff`` zeroes ``offline_timeout`` first, and it is on by
        default for a reason: an OFFLINE node is skipped entirely until that
        timeout (30 s) has elapsed since the last attempt, and back-to-back
        ``poll()`` calls advance real time by almost nothing. Without it the
        node is never re-contacted and can never recover, however healthy the
        mock now is. The zeroing persists for the rest of the test — that is
        the established pattern in the suites this verb replaces, and it only
        makes recovery deterministic (status still flips only when the node
        actually answers).
        """
        from src.mesh.feature_data import ConnectionStatus

        self.node(device_id).online()
        if clear_backoff:
            self.gateway.update_config({"offline_timeout": 0})

        for _ in range(max_polls):
            await self.poll()
            if self.node_status(device_id) is ConnectionStatus.ONLINE:
                return

        observed = self.node_status(device_id)
        raise AssertionError(
            f"drive_online({device_id!r}) — gateway still reports "
            f"{'no registered proxy' if observed is None else observed} after {max_polls} polls "
            f"(expected {ConnectionStatus.ONLINE}). clear_backoff={clear_backoff}; "
            f"offline_timeout={[sweep.tuning['offline_timeout'] for sweep in self.gateway.sweeps.values()]!r}."
        )

    async def restart_gateway_preserving_registry(self) -> None:
        """Restart the gateway the way a field restart actually looks.

        The distinction from :meth:`restart_gateway` is load-bearing, which is
        why both exist under names that cannot be confused. A bare
        ``restart_gateway()`` rebuilds the app with an **empty** mesh registry
        and never re-advertises, so every device stays unregistered — writes
        then travel the "device unknown to this gateway" branch. On a real
        gateway the nodes re-register within seconds of the first advertisement
        and the interesting question is what happens to *stored intent* across
        the reboot, which is the branch a restart scenario has to prove.

        This verb restarts and then advertises, leaving the fleet registered.
        Raises AssertionError if the fleet does not come back, because a silent
        empty registry would turn every later assertion into a test of the
        wrong branch.
        """
        await self.restart_gateway()
        await self.advertise()

        missing = sorted(set(self._nodes) - set(self.gateway.registered_nodes))
        if missing:
            raise AssertionError(
                f"restart_gateway_preserving_registry() — {len(missing)} node(s) did not "
                f"re-register within {_REGISTRATION_TIMEOUT}s: {missing}. "
                f"registered={sorted(self.gateway.registered_nodes)}"
            )

    async def wait_for_sync(
        self,
        device_id: str,
        feature_set: str,
        prop: str,
        status: Any,
        *,
        timeout_polls: int = 6,
    ) -> dict[str, Any]:
        """Poll until a property's sync status reaches ``status``; return its sync info.

        Replaces "poll a fixed number of times, then assert" — which passes or
        fails on how many cycles the author happened to write rather than on
        whether the value converged. Reads through the same HTTP surface the UI
        uses, so what the test proves is what an operator would see.

        ``status`` accepts a ``SyncStatusEnum`` or its wire string ("synced").
        On timeout the error names every status actually observed, which is
        almost always the answer to "why didn't it converge".
        """
        target = getattr(status, "value", status)
        node_id = self.node_id_for(device_id)
        observed: list[str | None] = []

        for _ in range(timeout_polls + 1):
            info = await self._read_sync_info(node_id, feature_set, prop)
            if info is not None:
                observed.append(info.get("syncStatus"))
                if info.get("syncStatus") == target:
                    return info
            else:
                observed.append(None)
            await self.poll()

        info = await self._read_sync_info(node_id, feature_set, prop)
        if info is not None and info.get("syncStatus") == target:
            return info

        raise AssertionError(
            f"wait_for_sync({device_id!r}, {feature_set}.{prop}) never reached {target!r} "
            f"within {timeout_polls} polls. Statuses seen, in order: {observed}. "
            f"Final sync info: {info!r}. (None means the property is not tracked in "
            f"sync state at all — no write has been accepted for it.)"
        )

    async def _read_sync_info(self, node_id: str, feature_set: str, prop: str) -> dict[str, Any] | None:
        """One read of a property's sync state, or None if it is not tracked."""
        resp = await self.client.get(f"/api/v1/nodes/{node_id}/properties/sync")
        if resp.status_code != 200:
            return None
        props = resp.json()["data"]["properties"].get(feature_set, {})
        info: dict[str, Any] | None = props.get(prop)
        return info

    def assert_never_delivered(self, device_id: str, feature_set: str, prop: str) -> None:
        """Assert the firmware never received a write for this property.

        The canonical proof of non-delivery. One-shot (RW) properties are
        self-clearing in the mock, so "reported never equalled desired" proves
        nothing — the node could have received the write and cleared it. The
        node-side received-writes ledger is the only witness that distinguishes
        "never sent" from "sent and forgotten", which is exactly the invariant
        a lost-write scenario turns on.
        """
        matches = [
            write
            for write in self.node(device_id).received_writes()
            if write.get("feature_set") == feature_set and write.get("property") == prop
        ]
        if matches:
            raise AssertionError(
                f"assert_never_delivered({device_id!r}, {feature_set}.{prop}) — the node "
                f"received {len(matches)} write(s) for it: {matches!r}"
            )

    # ─────────────────────────────────────────────────────────────────
    # Fleet-outage test support (used by test_fleet_outage_e2e.py)
    # ─────────────────────────────────────────────────────────────────

    def set_fleet_failure_tolerance(
        self,
        *,
        max_failed_polls: int = 1000,
        offline_timeout: int = 1,
    ) -> None:
        """Raise the gateway's failure tolerance so a whole-fleet outage can be
        driven for many consecutive poll cycles without nodes dropping to
        OFFLINE and being skipped.

        Why this exists: the harness runs in real wall/monotonic time (no
        TestClock by default). With the default ``max_failed_polls`` (3), every
        node transitions to ConnectionStatus.OFFLINE after 3 failed cycles, and an
        OFFLINE node is only re-polled once ``offline_timeout`` (default 30s)
        of monotonic time has elapsed since its last attempt. Real time barely
        advances between back-to-back ``poll()`` calls, so OFFLINE nodes get
        skipped, ``nodes_to_poll`` goes empty, and
        the mesh's ``consecutive_all_timeout_cycles`` stops incrementing after 3.

        Raising ``max_failed_polls`` keeps nodes ONLINE (mirrors the proven
        unit fixture in test_mesh_timeout_detection.py, which uses
        ``max_failed_polls=50``); lowering ``offline_timeout`` is belt-and-
        suspenders so even a node that did flip OFFLINE would be retried every
        cycle. Either way every cycle has ``successes == 0`` and the fleet
        stall counter advances deterministically.

        Test-only: mutates gateway runtime config via the public
        ``update_config`` method. No production behavior is added.
        """
        self.gateway.update_config(
            {
                "max_failed_polls": max_failed_polls,
                "offline_timeout": offline_timeout,
            }
        )

    def pin_offline_detection(
        self,
        *,
        max_failed_polls: int = 2,
        offline_timeout: int = 0,
    ) -> None:
        """Make node OFFLINE detection deterministic under a TestClock.

        The inverse of :meth:`set_fleet_failure_tolerance`. A suite that wants a
        *silenced* node to drop to OFFLINE quickly and predictably (e.g. the
        suite ageing a dark node out) can ``advance_time`` past
        ``offline_timeout``: ``NodeConnectivity.should_retry_offline`` measures
        elapsed time on ``clock.monotonic()``, which the TestClock drives
        alongside the epoch clock. This helper is the belt-and-suspenders
        option for suites that want the miss count to
        advance by exactly one per back-to-back ``poll()`` without any clock
        arithmetic.

        Pinning ``offline_timeout=0`` makes ``should_retry_offline`` always true
        for an OFFLINE node (``duration_since_monotonic`` is non-negative), so a
        silenced node is re-polled every single cycle regardless of real time and
        its miss count advances by exactly one per ``poll()``. A low
        ``max_failed_polls`` (default 2) then drives it OFFLINE within a fixed,
        small number of polls. Live nodes are unaffected: every successful poll
        resets ``failed_polls`` to 0 (``mark_online``), so a node that keeps
        answering never approaches the threshold.

        Takes effect on the next poll cycle (``poll_all_once`` re-reads
        ``offline_timeout`` from config each cycle). Test-only: mutates gateway
        runtime config via the public ``update_config`` method. No production
        behavior is added.
        """
        self.gateway.update_config(
            {
                "max_failed_polls": max_failed_polls,
                "offline_timeout": offline_timeout,
            }
        )

    def kill_coap_reader(self, *, ramp_bytes_per_sample: int = 400) -> None:
        """Simulate the gateway's CoAP socket reader dying.

        Two symptoms, together, because only the pair is diagnostic:

        * **outbound still sends, nothing ever comes back** — every node times
          out at once while the poll loop keeps transmitting, and the nodes
          themselves are healthy and still processing what they receive; and
        * **the kernel receive queue climbs** at a steady rate and never
          drains, which is the only signal that distinguishes this from a
          radio-side outage.

        ``ramp_bytes_per_sample`` defaults to 400 B, a realistic climb for a
        dead reader on a busy mesh. The gateway samples once per watchdog tick,
        so a caller advancing simulated time sees a steady ramp.

        Undone by :meth:`revive_coap_reader`, which is what a context reset
        achieves in production — see ``restart_context`` on the mock RPC.
        """
        self.gateway.rpc.kill_reader()
        depth = {"bytes": 0}

        def climbing_recvq() -> int:
            depth["bytes"] += ramp_bytes_per_sample
            return depth["bytes"]

        self.gateway._recvq_read_fn = climbing_recvq

    async def simulate_coap_reader_death(self, *, duration_sec: float = 60.0) -> None:
        """Fleet-wide reader death for a bounded window, then recovery.

        The chaos-harness form of :meth:`kill_coap_reader`. ``duration_sec``
        models the gap between the reader dying and a context reset rebuilding
        the socket, which the recvq watchdog sets.
        Recovery is in a ``finally`` so a failing scenario cannot leave the
        rest of the run polling a permanently deaf gateway and blame the next
        fault for it.
        """
        self.kill_coap_reader()
        try:
            await sleep(duration_sec)
        finally:
            self.revive_coap_reader()

    def revive_coap_reader(self) -> None:
        """Restore inbound delivery and drain the simulated receive queue."""
        self.gateway.rpc.revive_reader()
        self.gateway._recvq_read_fn = lambda: 0

    def pin_recvq_depth(self, depth: int | None) -> None:
        """Force the sampled receive-queue depth to a fixed value (or None).

        For tests that need one specific reading — an empty queue during a
        radio-side stall, or "no sampler available" — without simulating a
        whole fault.
        """
        self.gateway._recvq_read_fn = lambda: depth

    def all_nodes_offline(self) -> None:
        """Take every mock node offline (each stops responding to polls).

        Drives the per-node ``NodeHandle.offline()`` verb for every node in the
        fleet. Takes effect on the next ``poll()``. This is the software-visible
        shape of a fleet-wide reader death: every node times out at once.
        """
        for device_id in self._nodes:
            self.node(device_id).offline()

    def all_nodes_online(self) -> None:
        """Bring every mock node back online (each resumes responding)."""
        for device_id in self._nodes:
            self.node(device_id).online()

    async def simulate_fleet_stall_for(self, *, duration_sec: float = 420.0) -> int:
        """Silence the whole fleet for ``duration_sec``, polling throughout.

        Returns the number of failed polls the gateway actually observed.

        This drives the gateway's own stall machinery rather than injecting
        stall state directly: with every node quiet, polls fail fleet-wide and
        the gateway counts the cycles.

        Polling is the load-bearing part. The harness runs no background poll
        loop, so a stall nobody polls through is one the gateway never sees:
        the fleet is quiet, but nothing has failed. The fleet is brought back
        before returning: the stall has a duration, and a caller asserting on
        recovery needs the nodes answering again. The 10 s step keeps the
        cadence near the configured ``polling_interval`` (5 s).
        """
        step_sec = 10.0
        self.all_nodes_offline()
        failures = await self.poll_through(duration_sec, cycles=max(1, int(duration_sec // step_sec)))
        self.all_nodes_online()
        return failures

    async def register_all_nodes(self) -> None:
        """Send a fresh UDP register RPC from every mock node.

        Mirrors the production recovery signal: each node re-announces itself
        after a drop. Routes through ``NodeHandle.simulate_udp_register()``,
        which delivers a real CBOR ``["register", [device_id]]`` packet through
        the in-memory bus to the gateway's registration handler, firing the
        wired rejoin observers exactly as in production.
        """
        for device_id in self._nodes:
            await self.node(device_id).simulate_udp_register()

    @property
    def node_count(self) -> int:
        """Number of mock nodes in this harness."""
        return len(self._nodes)

    def node(self, device_id: str) -> NodeHandle:
        """Get a NodeHandle for controlling a specific mock node."""
        if device_id not in self._nodes:
            available = sorted(self._nodes.keys())
            msg = f"Node '{device_id}' not found. Available: {available}"
            raise KeyError(msg)
        if device_id not in self._handles:
            self._handles[device_id] = self.node_handle_class(self._nodes[device_id])
        return self._handles[device_id]

    @property
    def nodes(self) -> dict[str, MockNode]:
        return self._nodes

    # ─────────────────────────────────────────────────────────────────
    # Tag scanning
    # ─────────────────────────────────────────────────────────────────

    async def enable_tag_scanning_on_node(self, device_id: str) -> None:
        """Attach a TagScanner to an existing test node (idempotent).

        Mutates the node's `_tag_scanner` attribute to a fresh TagScanner if
        it was None; otherwise this is a no-op (existing scanner state is
        preserved). Must be called after start() (i.e. after `_nodes` is
        populated).

        Test-only hook: bypass MockNode's tag_scanning constructor flag so we
        can flip scanning on for nodes the default scenario built without it.
        Production code never mutates _tag_scanner.
        """
        # async kept for forward-compatibility with potential per-tag advertise hops
        node = self._nodes[device_id]
        if getattr(node, "_tag_scanner", None) is None:
            node._tag_scanner = TagScanner()

    def tag_scanner(self, device_id: str) -> TagScanner:
        """Return the TagScanner for a node. Raises AssertionError if scanning is off."""
        node = self._nodes[device_id]
        scanner = getattr(node, "_tag_scanner", None)
        assert scanner is not None, (
            f"node '{device_id}' has no TagScanner; call harness.enable_tag_scanning_on_node('{device_id}') first"
        )
        return scanner

    async def add_tag_to_node(self, device_id: str, mac: int, rssi: float, *, name: str | None = None) -> None:
        """Convenience: register the tag, observe it at the node, record observation.

        Saves and restores both `scan_en` and `rssi_thresh` on the scanner so the
        observation actually lands regardless of the scanner's current settings.
        Mirrors the pattern in MockNetwork._apply_initial_observations and the
        /world/tags/{mac}/observations bulk-place HTTP route.
        """
        # async kept for forward-compatibility with potential per-tag advertise hops
        scanner = self.tag_scanner(device_id)
        self.world_tags.register(mac, name=name)
        previous_scan_en = scanner.scan_en
        previous_rssi_thresh = scanner.rssi_thresh
        scanner.scan_en = True
        # Lower the threshold below the requested RSSI when needed so add_tag
        # accepts the observation. Mirrors bulk_place_observations in
        # control/routes/world.py (which uses int(obs.rssi) - 1) — rssi_thresh
        # is typed as int, so we keep the assignment int.
        if rssi < scanner.rssi_thresh:
            scanner.rssi_thresh = int(rssi) - 1
        try:
            scanner.add_tag(mac, rssi)
        finally:
            scanner.scan_en = previous_scan_en
            scanner.rssi_thresh = previous_rssi_thresh
        self.world_tags.record_observation(mac, device_id)

    # ─────────────────────────────────────────────────────────────────
    # HTTP / gateway accessors (re-resolve through current runner)
    # ─────────────────────────────────────────────────────────────────

    @property
    def client(self) -> AsyncClient:
        if self._runner is None:
            raise RuntimeError("harness.client not available before start()")
        return self._runner.client

    @property
    def gateway(self) -> MeshGateway:
        if self._runner is None:
            raise RuntimeError("harness.gateway not available before start()")
        return self._runner.gateway

    @property
    def app(self) -> FastAPI:
        if self._runner is None:
            raise RuntimeError("harness.app not available before start()")
        return self._runner.app

    @property
    def node_registry(self) -> Any:
        """Domain NodeRegistry for the running app.

        Indexes domain Node aggregates by device_id (MAC). Tests that
        need to assert on accumulated feature_data after a poll cycle
        read through this — Node is the canonical home for that state.
        """
        if self._runner is None:
            raise RuntimeError("harness.node_registry not available before start()")
        return self._runner.app.state.node_registry

    @property
    def node_index(self) -> Any:
        """NodeIndex (bidirectional MAC <-> node_id mapping)."""
        if self._runner is None:
            raise RuntimeError("harness.node_index not available before start()")
        return self._runner.app.state.node_index

    def node_id_for(self, mac: str) -> str:
        """Resolve a device MAC to its node_id.

        Looks up first via NodeIndex — hydrated at boot from persisted
        NodeConfig records and kept current thereafter by the
        NodeConfig store observer, so auto-commissioned devices resolve
        as soon as their config is written. Falls back to walking the
        in-memory Store, which covers a config written by a path that
        bypasses the observer.

        Raises KeyError if the device has no NodeConfig in either
        place (typically because no poll has landed yet — call
        ``advertise()`` and ``poll()`` first).
        """
        node_id = self.node_index.node_for(mac)
        if node_id is not None:
            return str(node_id)

        # Fallback: walk the in-memory Store for an auto-commissioned
        # config that the index has not yet seen.
        from src.core.devices.records import NodeConfig

        store = self._runner.app.state.store  # type: ignore[union-attr]
        if store is not None:
            for node_config in store.get_all(NodeConfig):
                if node_config.device_id == mac:
                    return str(node_config.node_id)

        known_index = self.node_index.all_device_ids()
        raise KeyError(f"no node commissioned for device {mac!r}; known node_index device_ids: {known_index}")

    # ─────────────────────────────────────────────────────────────────
    # Time control (only valid when use_test_clock=True)
    # ─────────────────────────────────────────────────────────────────

    def advance_time(self, seconds: float) -> None:
        """Advance the TestClock by the given number of seconds.

        Raises RuntimeError if the harness was not constructed with
        use_test_clock=True (opt in via @pytest.mark.parametrize).
        """
        if self._test_clock is None:
            raise RuntimeError(
                "advance_time() requires use_test_clock=True. "
                "Opt in via @pytest.mark.parametrize('harness', [True], indirect=True)"
            )
        self._test_clock.advance(seconds)

    def advance_time_minutes(self, minutes: float) -> None:
        """Convenience wrapper: advance the TestClock by the given number of minutes."""
        self.advance_time(minutes * 60)
