# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Connectivity issue nodes for testing offline detection.

ConnectivityIssueNode: Cycles between flaky/offline/normal modes
RegisterThenDieNode: Registers once then goes offline permanently
FlapAfterNNode: Responds to exactly N polls then goes silent (deterministic)
DeafAfterNNode: Responds to N polls, then keeps registering but never answers
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from src.core.shared import clock
from src.simulation.mock.core.base_node import MockNode
from src.simulation.sim_random import sim_rng

if TYPE_CHECKING:
    from src.mesh.coap_rpc import CoAPRPC
    from src.mesh.udp6_rpc import UDP6RPC

log = logging.getLogger(__name__)


class ConnectivityIssueNode(MockNode):
    """Mock node with simulated connectivity problems.

    Cycles between three connectivity modes:
    - flaky: 30% chance to timeout on each poll (70% of time)
    - offline: Completely unresponsive (15% of time)
    - normal: Responds to all polls (15% of time)

    Tests gateway offline detection, retry logic, and reconnection handling.
    """

    def __init__(
        self,
        device_id: str,
        coap_rpc: CoAPRPC | None = None,
        udp_rpc: UDP6RPC | None = None,
        flaky_probability: float = 0.70,
        offline_probability: float = 0.15,
    ):
        """Initialize a ConnectivityIssueNode.

        Args:
            device_id: Unique identifier for this node
            coap_rpc: CoAP RPC instance (optional)
            udp_rpc: UDP RPC instance (optional)
            flaky_probability: Probability of being in flaky mode (default 0.70)
            offline_probability: Probability of being in offline mode (default 0.15)
        """
        super().__init__(device_id, coap_rpc, udp_rpc)
        self.flaky_probability = flaky_probability
        self.offline_probability = offline_probability
        self.connectivity_mode_start = asyncio.get_event_loop().time()
        self.current_mode = "flaky"
        self.mode_end_time = 0.0
        self._decide_connectivity_mode()

    @property
    def node_type(self) -> str:
        """Return the node type identifier."""
        return "connectivity_issue"

    def _decide_connectivity_mode(self) -> None:
        """Choose connectivity mode based on weighted random chance."""
        rand = sim_rng.random()
        if rand < self.flaky_probability:
            self.current_mode = "flaky"
            duration = sim_rng.uniform(120, 240)  # 2-4 minutes
        elif rand < self.flaky_probability + self.offline_probability:
            self.current_mode = "offline"
            duration = sim_rng.uniform(60, 120)  # 1-2 minutes
        else:
            self.current_mode = "normal"
            duration = sim_rng.uniform(90, 180)  # 1.5-3 minutes

        self.mode_end_time = asyncio.get_event_loop().time() + duration
        log.info(f"[{self.device_id}] Connectivity mode: {self.current_mode.upper()} " f"for {duration:.0f}s")

    def _check_mode_transition(self) -> None:
        """Check if should transition to new connectivity mode."""
        if asyncio.get_event_loop().time() >= self.mode_end_time:
            self._decide_connectivity_mode()

    async def handle_advertisement(self, remote_addr: tuple[str, int], args: list[Any]) -> None:
        """Override to sometimes ignore advertisements."""
        self._check_mode_transition()

        if self.current_mode == "offline":
            log.debug(f"[{self.device_id}] Ignoring advertisement (offline mode)")
            return
        if self.current_mode == "flaky" and sim_rng.random() < 0.30:
            log.debug(f"[{self.device_id}] Ignoring advertisement (flaky mode)")
            return

        await super().handle_advertisement(remote_addr, args)

    async def handle_get(self, request: Any, args: list[Any]) -> dict[int, Any] | None:
        """Override to sometimes timeout or fail."""
        self._check_mode_transition()

        if self.current_mode == "offline":
            log.debug(f"[{self.device_id}] Not responding (offline mode)")
            raise TimeoutError("Node offline")
        if self.current_mode == "flaky" and sim_rng.random() < 0.30:
            log.debug(f"[{self.device_id}] Simulating timeout (flaky mode)")
            await asyncio.sleep(15)  # Longer than RPC_TIMEOUT_SEC
            raise TimeoutError("Simulated timeout")

        return await super().handle_get(request, args)

    def get_state(self) -> Any:
        """Get current node state with connectivity info."""
        state = super().get_state()
        state.online = self.current_mode != "offline"
        state.extra = {
            "connectivity_mode": self.current_mode,
        }
        return state


class RegisterThenDieNode(MockNode):
    """Mock node that registers then dies permanently.

    Simulates a node that:
    - Responds to initial advertisement and registers
    - Responds normally for 10-15 polls
    - Then stops responding forever

    Tests gateway offline detection for permanent failures.
    """

    def __init__(
        self,
        device_id: str,
        coap_rpc: CoAPRPC | None = None,
        udp_rpc: UDP6RPC | None = None,
        min_responses: int = 10,
        max_responses: int = 15,
    ):
        """Initialize a RegisterThenDieNode.

        Args:
            device_id: Unique identifier for this node
            coap_rpc: CoAP RPC instance (optional)
            udp_rpc: UDP RPC instance (optional)
            min_responses: Minimum responses before dying
            max_responses: Maximum responses before dying
        """
        super().__init__(device_id, coap_rpc, udp_rpc)
        self.has_registered = False
        self.response_count = 0
        self.max_responses = sim_rng.randint(min_responses, max_responses)
        self.is_dead = False

    @property
    def node_type(self) -> str:
        """Return the node type identifier."""
        return "register_then_die"

    async def handle_advertisement(self, remote_addr: tuple[str, int], args: list[Any]) -> None:
        """Only respond to first advertisement."""
        if not self.has_registered:
            log.info(f"[{self.device_id}] Registering (will respond {self.max_responses} times)...")
            await super().handle_advertisement(remote_addr, args)
            self.has_registered = True

    async def handle_get(self, request: Any, args: list[Any]) -> dict[int, Any] | None:
        """Respond normally until death threshold reached."""
        if self.is_dead:
            log.debug(f"[{self.device_id}] DEAD - not responding")
            await asyncio.sleep(15)
            return None

        self.response_count += 1

        if self.response_count <= self.max_responses:
            log.debug(f"[{self.device_id}] Responding ({self.response_count}/{self.max_responses})")
            return await super().handle_get(request, args)
        self.is_dead = True
        self._online = False
        log.warning(f"[{self.device_id}] Responded {self.max_responses} times. PERMANENTLY OFFLINE.")
        await asyncio.sleep(15)
        return None

    def get_state(self) -> Any:
        """Get current node state with death status."""
        state = super().get_state()
        state.online = not self.is_dead
        state.extra = {
            "has_registered": self.has_registered,
            "response_count": self.response_count,
            "max_responses": self.max_responses,
            "is_dead": self.is_dead,
        }
        return state


class FlapAfterNNode(MockNode):
    """Mock node that responds to exactly N polls then goes silent — permanently.

    NOTE ON THE NAME: despite "flap", this is a one-way stop, not a toggle —
    once the cutoff is reached the node stays silent for its lifetime (like
    RegisterThenDieNode). ``stop_after_n`` would be a clearer name; the
    ``flap_after_n`` template id is kept stable for now to avoid churning the
    scenario-schema contract.

    Deterministic counterpart to RegisterThenDieNode: instead of a random
    response budget (randint(min, max)), this node answers exactly
    ``responses_before_drop`` CoAP polls and then stops responding forever.

    The silence mechanism matches RegisterThenDieNode — after the cutoff,
    handle_get sleeps past RPC_TIMEOUT_SEC (src/mesh/gateway.py: 10s) and
    returns None, so the gateway observes a timeout and drives the node
    OFFLINE. Use it to reliably reproduce the "answers then stops" failure
    shape (e.g. lost-ACK / dedup repro) without ConnectivityIssueNode's
    randomness.

    Config (via scenario YAML / control plane):
        responses_before_drop: int (default 3). Values <= 0 mean "never
        respond" (immediate silence) rather than an error.
    """

    def __init__(
        self,
        device_id: str,
        coap_rpc: CoAPRPC | None = None,
        udp_rpc: UDP6RPC | None = None,
        responses_before_drop: int = 3,
    ):
        """Initialize a FlapAfterNNode.

        Args:
            device_id: Unique identifier for this node.
            coap_rpc: CoAP RPC instance (optional).
            udp_rpc: UDP RPC instance (optional).
            responses_before_drop: Exact number of polls to answer before
                going silent. Clamped to a floor of 0; a non-positive value
                makes the node go silent on its very first poll.
        """
        super().__init__(device_id, coap_rpc, udp_rpc)
        self.has_registered = False
        self.response_count = 0
        # Deterministic cutoff. Clamp negatives to 0 so a misconfigured
        # scenario yields "immediate silence" instead of a crash, and the
        # never-respond path is reachable.
        self.responses_before_drop = max(0, int(responses_before_drop))
        self.is_dead = False

    @property
    def node_type(self) -> str:
        """Return the node type identifier."""
        return "flap_after_n"

    async def handle_advertisement(self, remote_addr: tuple[str, int], args: list[Any]) -> None:
        """Only respond to the first advertisement (register once)."""
        if not self.has_registered:
            log.info(f"[{self.device_id}] Registering (will respond {self.responses_before_drop} times)...")
            await super().handle_advertisement(remote_addr, args)
            self.has_registered = True

    async def handle_get(self, request: Any, args: list[Any]) -> dict[int, Any] | None:
        """Respond for the first N polls, then go silent deterministically."""
        if self.is_dead:
            log.debug(f"[{self.device_id}] SILENT - not responding")
            await asyncio.sleep(15)  # Longer than RPC_TIMEOUT_SEC (10s)
            return None

        self.response_count += 1

        if self.response_count <= self.responses_before_drop:
            log.debug(f"[{self.device_id}] Responding ({self.response_count}/{self.responses_before_drop})")
            return await super().handle_get(request, args)

        self.is_dead = True
        self._online = False
        log.warning(f"[{self.device_id}] Responded {self.responses_before_drop} times. NOW SILENT (timeout).")
        await asyncio.sleep(15)  # Longer than RPC_TIMEOUT_SEC (10s)
        return None

    def get_state(self) -> Any:
        """Get current node state with flap diagnostics."""
        state = super().get_state()
        state.online = not self.is_dead
        state.extra = {
            "has_registered": self.has_registered,
            "response_count": self.response_count,
            "responses_before_drop": self.responses_before_drop,
            "is_dead": self.is_dead,
        }
        return state


class DeafAfterNNode(MockNode):
    """Mock node that answers N polls, then keeps registering but never answers.

    This is a rejoin failure a firmware roll-out can leave behind: the
    node still hears the gateway's multicast advertisements, so it re-sends its
    registration on every one, but the gateway's unicast CoAP requests never
    reach it. Firmware re-registers on every advertisement until a gateway
    request gets through (``net_mon.c``), so for a node in this state the
    registrations never stop.

    That combination is what no other mock produces. The base node registers
    once per new advertisement hash, and ``FlapAfterNNode`` registers once in
    its lifetime, so neither exercises "registered while OFFLINE" — the case
    where registration must not be mistaken for the node being back.

    Config (via scenario YAML / control plane):
        responses_before_deaf: int (default 3). Polls answered before going
            deaf. Answering at least once makes the gateway treat later
            registrations as rejoins. Values <= 0 mean deaf from the start.
        recover_after_s: float | None (default None). Seconds after going deaf
            at which the node hears the gateway again and answers normally.
            None means it never recovers.
    """

    def __init__(
        self,
        device_id: str,
        coap_rpc: CoAPRPC | None = None,
        udp_rpc: UDP6RPC | None = None,
        responses_before_deaf: int = 3,
        recover_after_s: float | None = None,
    ):
        """Initialize a DeafAfterNNode.

        Args:
            device_id: Unique identifier for this node.
            coap_rpc: CoAP RPC instance (optional).
            udp_rpc: UDP RPC instance (optional).
            responses_before_deaf: Polls to answer before going deaf. Clamped
                to a floor of 0.
            recover_after_s: Seconds of deafness before the node answers again,
                or None to stay deaf.
        """
        super().__init__(device_id, coap_rpc, udp_rpc)
        self.response_count = 0
        self.responses_before_deaf = max(0, int(responses_before_deaf))
        self.recover_after_s = recover_after_s
        self.deaf_since: float | None = clock.epoch() if self.responses_before_deaf == 0 else None
        self.registrations_while_deaf = 0

    @property
    def node_type(self) -> str:
        """Return the node type identifier."""
        return "deaf_after_n"

    @property
    def is_deaf(self) -> bool:
        """True while the node hears advertisements but not the gateway's requests."""
        if self.deaf_since is None:
            return False
        if self.recover_after_s is None:
            return True
        return clock.epoch() < self.deaf_since + self.recover_after_s

    async def handle_advertisement(self, remote_addr: tuple[str, int], args: list[Any]) -> None:
        """Register on every advertisement while deaf, as firmware does."""
        if self.is_deaf:
            # Forget the last hash so the base handler registers again: nothing
            # has reached the node to tell it the gateway already knows it.
            self.last_adv_hash = None
            self.registrations_while_deaf += 1
        await super().handle_advertisement(remote_addr, args)

    async def handle_get(self, request: Any, args: list[Any]) -> dict[int, Any] | None:
        """Answer the first N polls; while deaf, let every poll time out."""
        if self.is_deaf:
            await clock.sleep(15)  # Longer than the gateway's RPC timeout
            return None
        if self.deaf_since is None:
            self.response_count += 1
            if self.response_count > self.responses_before_deaf:
                self.deaf_since = clock.epoch()
                self._online = False
                log.warning(f"[{self.device_id}] Answered {self.responses_before_deaf} polls. NOW DEAF.")
                await clock.sleep(15)
                return None
        self._online = True
        return await super().handle_get(request, args)

    def get_state(self) -> Any:
        """Get current node state with deafness diagnostics."""
        state = super().get_state()
        state.online = not self.is_deaf
        state.extra = {
            "response_count": self.response_count,
            "responses_before_deaf": self.responses_before_deaf,
            "recover_after_s": self.recover_after_s,
            "is_deaf": self.is_deaf,
            "registrations_while_deaf": self.registrations_while_deaf,
        }
        return state
