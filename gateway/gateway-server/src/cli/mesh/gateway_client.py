# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Interactive CLI for mesh gateway testing and node management.

This tool lets firmware developers exercise the Wi-SUN mesh and the CBOR data
model (features_desc.py / feature_encoder.py) against a live network, without
standing up the full gateway server (FastAPI, SQLite, the ingestion pipeline,
etc.). It stands up a bare MeshGateway (the CoAP/UDP6 transport plus per-node
property-sync managers) and provides an interactive menu for polling, setting
desired properties, and sending RPCs.

It reuses the production mesh slice (``src/mesh/``) and the core's property-sync
managers exactly as they ship on the gateway.

Usage, from gateway/gateway-server/:
    uv run gateway-cli
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from typing import TYPE_CHECKING, Any, Optional

from src.mesh.ansi_term import *  # noqa: F403 — ANSI terminal color constants
from src.mesh.coap_rpc import CoAPRPC
from src.mesh.gateway import MeshGateway
from src.mesh.udp6_rpc import UDP6RPC
from src.mesh.wire import ADVERTISE_PORT, ALL_NODES, COAP_PORT, REGISTER_PORT

if TYPE_CHECKING:
    from src.mesh.node_proxy import TransportNodeProxy

log = logging.getLogger(__name__)


async def async_input(prompt: str) -> str:
    """Non-blocking async input that allows other tasks to run."""
    print(prompt, end='', flush=True)
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, sys.stdin.readline)


def _deep_merge_feature_data(store: dict[str, Any], update: dict[str, Any]) -> None:
    """Merge a differential poll result into the accumulated per-node store.

    ``update`` is the decoded change set from the last poll, shaped as
    ``{feature_set: {prop: value}}``. Feature data lives in the domain Node
    aggregate inside the gateway, not on the transport proxy, so this CLI keeps
    its own running snapshot from the gateway's update callback.
    """
    for fs_name, props in update.items():
        if isinstance(props, dict):
            store.setdefault(fs_name, {}).update(props)
        else:
            store[fs_name] = props


class GatewayTestCLI:
    """Interactive command-line interface for mesh gateway testing."""

    def __init__(self, gateway: MeshGateway):
        self.gateway = gateway
        self.running = True
        self.polling_enabled = True
        self.advertising_enabled = True

        # Latest accumulated feature data per node MAC, fed by the gateway's
        # update callback.
        self.node_features: dict[str, dict[str, Any]] = {}

        # Background tasks
        self.poll_task: Optional[asyncio.Task[None]] = None
        self.adv_task: Optional[asyncio.Task[None]] = None

    def on_node_update(self, node: TransportNodeProxy, update_data: dict[str, Any]) -> None:
        """Gateway update callback — accumulate per-node feature data.

        Called after every poll. ``update_data`` is the differential change set
        (empty dict means the node was polled but reported nothing new).
        """
        store = self.node_features.setdefault(node.mac, {})
        if update_data:
            _deep_merge_feature_data(store, update_data)

    async def start_background_tasks(self) -> None:
        """Start polling and advertising tasks based on current settings."""
        if self.polling_enabled and self.poll_task is None:
            self.poll_task = asyncio.create_task(self.gateway.poll_nodes_periodically())
            print(f"{ANSI_FG_GREEN}✓ Polling enabled{ANSI_RESET}")

        if self.advertising_enabled and self.adv_task is None:
            self.adv_task = asyncio.create_task(self.gateway.advertise_periodically())
            print(f"{ANSI_FG_GREEN}✓ Advertising enabled{ANSI_RESET}")

    async def stop_background_tasks(self) -> None:
        """Stop all background tasks."""
        if self.poll_task:
            self.poll_task.cancel()
            try:
                await self.poll_task
            except asyncio.CancelledError:
                pass
            self.poll_task = None

        if self.adv_task:
            self.adv_task.cancel()
            try:
                await self.adv_task
            except asyncio.CancelledError:
                pass
            self.adv_task = None

    def print_menu(self) -> None:
        """Display the main menu."""
        poll_status = f"{ANSI_FG_GREEN}ENABLED{ANSI_RESET}" if self.polling_enabled else f"{ANSI_FG_RED}DISABLED{ANSI_RESET}"
        adv_status = f"{ANSI_FG_GREEN}ENABLED{ANSI_RESET}" if self.advertising_enabled else f"{ANSI_FG_RED}DISABLED{ANSI_RESET}"

        print(f"\n{ANSI_FG_CYAN}{'='*60}{ANSI_RESET}")
        print(f"{ANSI_FG_CYAN}Mesh Gateway Test CLI{ANSI_RESET}")
        print(f"{ANSI_FG_CYAN}{'='*60}{ANSI_RESET}")
        print(f"Status: Polling {poll_status} | Advertising {adv_status}")
        print(f"Registered Nodes: {len(self.gateway.registered_nodes)}")
        print(f"{ANSI_FG_CYAN}{'='*60}{ANSI_RESET}")
        print("\nCommands:")
        print("  1) Toggle polling (currently: {})".format("ON" if self.polling_enabled else "OFF"))
        print("  2) Toggle advertising (currently: {})".format("ON" if self.advertising_enabled else "OFF"))
        print("  3) Show registered nodes")
        print("  4) Show poll statistics")
        print("  5) Display node feature sets (JSON)")
        print("  6) Set desired properties for node")
        print("  7) Send RPC to node")
        print("  8) Manual poll single node")
        print("  9) Manual advertise once")
        print("  0) Quit")
        print()

    async def toggle_polling(self) -> None:
        """Toggle polling on/off."""
        self.polling_enabled = not self.polling_enabled

        if self.polling_enabled:
            # Start polling task
            if self.poll_task is None or self.poll_task.done():
                self.poll_task = asyncio.create_task(self.gateway.poll_nodes_periodically())
            print(f"{ANSI_FG_GREEN}✓ Polling enabled{ANSI_RESET}")
        else:
            # Stop polling task
            if self.poll_task and not self.poll_task.done():
                self.poll_task.cancel()
                try:
                    await self.poll_task
                except asyncio.CancelledError:
                    pass
                self.poll_task = None
            print(f"{ANSI_FG_YELLOW}⚠ Polling disabled{ANSI_RESET}")

    async def toggle_advertising(self) -> None:
        """Toggle advertising on/off."""
        self.advertising_enabled = not self.advertising_enabled

        if self.advertising_enabled:
            # Start advertising task
            if self.adv_task is None or self.adv_task.done():
                self.adv_task = asyncio.create_task(self.gateway.advertise_periodically())
            print(f"{ANSI_FG_GREEN}✓ Advertising enabled{ANSI_RESET}")
        else:
            # Stop advertising task
            if self.adv_task and not self.adv_task.done():
                self.adv_task.cancel()
                try:
                    await self.adv_task
                except asyncio.CancelledError:
                    pass
                self.adv_task = None
            print(f"{ANSI_FG_YELLOW}⚠ Advertising disabled{ANSI_RESET}")

    def show_nodes(self) -> None:
        """Display all registered nodes."""
        if not self.gateway.registered_nodes:
            print(f"{ANSI_FG_YELLOW}No nodes registered yet{ANSI_RESET}")
            return

        print(f"\n{ANSI_FG_CYAN}Registered Nodes:{ANSI_RESET}")
        print(f"{ANSI_FG_CYAN}{'-'*80}{ANSI_RESET}")

        for idx, (mac, node) in enumerate(self.gateway.registered_nodes.items(), 1):
            status_color = {
                "online": ANSI_FG_GREEN,
                "offline": ANSI_FG_RED,
                "unknown": ANSI_FG_YELLOW,
            }.get(node.status.value, ANSI_RESET)

            features = self.node_features.get(mac, {})
            feature_names = ", ".join(features.keys()) if features else "none"

            print(f"  {idx}. {ANSI_FG_CYAN}{mac}{ANSI_RESET}")
            print(f"     Status: {status_color}{node.status.value}{ANSI_RESET}")
            print(f"     URI: {node.uri}")
            print(f"     Features: {feature_names}")
            print(f"     Polls: {node.response_count}/{node.poll_count}")
            if node.last_response_time:
                age = time.time() - node.last_response_time
                print(f"     Last response: {age:.1f}s ago")
            print()

    def show_poll_stats(self) -> None:
        """Display poll statistics for all registered nodes."""
        if not self.gateway.registered_nodes:
            print(f"{ANSI_FG_YELLOW}No nodes registered yet{ANSI_RESET}")
            return

        print(f"\n{ANSI_FG_CYAN}Poll Statistics:{ANSI_RESET}")
        print(f"{ANSI_FG_CYAN}{'-'*100}{ANSI_RESET}")

        # Header
        print(f"{'Node MAC':<20} {'Status':<12} {'Sent':<8} {'Received':<10} {'Success%':<10} {'Last Response':<15}")
        print(f"{ANSI_FG_CYAN}{'-'*100}{ANSI_RESET}")

        for mac, node in sorted(self.gateway.registered_nodes.items()):
            # Status with color
            status_color = {
                "online": ANSI_FG_GREEN,
                "offline": ANSI_FG_RED,
                "unknown": ANSI_FG_YELLOW,
            }.get(node.status.value, ANSI_RESET)
            status_str = f"{status_color}{node.status.value:<12}{ANSI_RESET}"

            # Calculate success rate
            if node.poll_count > 0:
                success_rate = (node.response_count / node.poll_count) * 100
                success_str = f"{success_rate:.1f}%"
            else:
                success_str = "N/A"

            # Time since last response
            if node.last_response_time:
                age = time.time() - node.last_response_time
                if age < 60:
                    last_resp_str = f"{age:.1f}s ago"
                elif age < 3600:
                    last_resp_str = f"{age/60:.1f}m ago"
                else:
                    last_resp_str = f"{age/3600:.1f}h ago"
            else:
                last_resp_str = "never"

            print(f"{mac:<20} {status_str} {node.poll_count:<8} {node.response_count:<10} {success_str:<10} {last_resp_str:<15}")

        print(f"{ANSI_FG_CYAN}{'-'*100}{ANSI_RESET}")

        # Summary statistics
        total_polls = sum(n.poll_count for n in self.gateway.registered_nodes.values())
        total_responses = sum(n.response_count for n in self.gateway.registered_nodes.values())
        if total_polls > 0:
            overall_success = (total_responses / total_polls) * 100
            print(f"\nOverall: {total_polls} polls sent, {total_responses} responses received ({overall_success:.1f}% success rate)")
        print()

    async def select_node(self) -> Optional[TransportNodeProxy]:
        """Prompt user to select a node from the list."""
        if not self.gateway.registered_nodes:
            print(f"{ANSI_FG_YELLOW}No nodes registered{ANSI_RESET}")
            return None

        nodes = list(self.gateway.registered_nodes.values())

        print(f"\n{ANSI_FG_CYAN}Select a node:{ANSI_RESET}")
        for idx, node in enumerate(nodes, 1):
            status_color = {
                "online": ANSI_FG_GREEN,
                "offline": ANSI_FG_RED,
                "unknown": ANSI_FG_YELLOW,
            }.get(node.status.value, ANSI_RESET)
            print(f"  {idx}. {node.mac} [{status_color}{node.status.value}{ANSI_RESET}]")

        try:
            choice = (await async_input("\nEnter node number (or 'c' to cancel): ")).strip()
            if choice.lower() == 'c':
                return None

            idx = int(choice)
            if 1 <= idx <= len(nodes):
                return nodes[idx - 1]
            else:
                print(f"{ANSI_FG_RED}✗ Invalid selection{ANSI_RESET}")
                return None
        except ValueError:
            print(f"{ANSI_FG_RED}✗ Invalid input{ANSI_RESET}")
            return None

    async def show_node_features(self) -> None:
        """Display feature sets for a selected node in JSON format."""
        node = await self.select_node()
        if not node:
            return

        print(f"\n{ANSI_FG_CYAN}Feature Sets for {node.mac}:{ANSI_RESET}")
        print(f"{ANSI_FG_CYAN}{'-'*80}{ANSI_RESET}")

        features = self.node_features.get(node.mac, {})
        if not features:
            print(f"{ANSI_FG_YELLOW}No feature data received yet (poll the node first){ANSI_RESET}")
            return

        for fs_name, fs_data in features.items():
            print(f"\n{ANSI_FG_YELLOW}Feature Set: {fs_name}{ANSI_RESET}")
            try:
                print(json.dumps(fs_data, indent=2, default=str))
            except Exception as e:
                print(f"{ANSI_FG_RED}Error serializing data: {e}{ANSI_RESET}")
                print(f"Raw data: {fs_data}")

    async def set_desired_props(self) -> None:
        """Set desired properties for a node."""
        node = await self.select_node()
        if not node:
            return

        print(f"\n{ANSI_FG_CYAN}Set Desired Properties for {node.mac}{ANSI_RESET}")
        print("Enter JSON object in format: {\"feature_name\": {\"prop\": value}}")
        print("Example: {\"node\": {\"ledA1\": true}}")
        print()

        json_str = (await async_input("JSON: ")).strip()
        if not json_str:
            print(f"{ANSI_FG_YELLOW}Cancelled{ANSI_RESET}")
            return

        try:
            desired_data = json.loads(json_str)
        except json.JSONDecodeError as e:
            print(f"{ANSI_FG_RED}✗ Invalid JSON: {e}{ANSI_RESET}")
            return

        if not isinstance(desired_data, dict):
            print(f"{ANSI_FG_RED}✗ Must be a JSON object{ANSI_RESET}")
            return

        # The proxy takes one property at a time; fan the nested JSON out
        # into per-property writes through the node's PropertySyncManager.
        queued = 0
        for fs_name, props in desired_data.items():
            if not isinstance(props, dict):
                print(f"{ANSI_FG_RED}✗ '{fs_name}' must map to an object of properties{ANSI_RESET}")
                continue
            for prop, value in props.items():
                try:
                    state = node.set_desired_property(fs_name, prop, value)
                    queued += 1
                    print(f"  {ANSI_FG_GREEN}✓{ANSI_RESET} {fs_name}.{prop} = {value!r}  →  {state}")
                except Exception as e:
                    print(f"  {ANSI_FG_RED}✗ {fs_name}.{prop}: {e}{ANSI_RESET}")

        if queued:
            print(f"{ANSI_FG_GREEN}✓ {queued} desired propert{'y' if queued == 1 else 'ies'} queued for next poll{ANSI_RESET}")

    async def send_rpc(self) -> None:
        """Send an RPC call to a selected node."""
        node = await self.select_node()
        if not node:
            return

        print(f"\n{ANSI_FG_CYAN}Send RPC to {node.mac} ({node.uri}){ANSI_RESET}")

        func_name = (await async_input("Function name: ")).strip()
        if not func_name:
            print(f"{ANSI_FG_YELLOW}Cancelled{ANSI_RESET}")
            return

        args_str = (await async_input("Arguments (JSON array, e.g., [1, \"test\"] or [] for no args): ")).strip()
        if not args_str:
            args_str = "[]"

        try:
            args = json.loads(args_str)
            if not isinstance(args, list):
                print(f"{ANSI_FG_RED}✗ Arguments must be a JSON array{ANSI_RESET}")
                return

            print(f"\n{ANSI_FG_CYAN}Sending RPC: {func_name}({args}){ANSI_RESET}")

            # Send RPC directly using the gateway's CoAP RPC transport
            response = await self.gateway.rpc.send_rpc(node.uri, func_name, args)

            print(f"\n{ANSI_FG_GREEN}✓ Response received:{ANSI_RESET}")
            try:
                print(json.dumps(response, indent=2, default=str))
            except Exception:
                print(response)

        except json.JSONDecodeError as e:
            print(f"{ANSI_FG_RED}✗ Invalid JSON for arguments: {e}{ANSI_RESET}")
        except Exception as e:
            print(f"{ANSI_FG_RED}✗ RPC failed: {e}{ANSI_RESET}")

    async def manual_poll_node(self) -> None:
        """Manually poll a single node."""
        node = await self.select_node()
        if not node:
            return

        print(f"\n{ANSI_FG_CYAN}Polling {node.mac}...{ANSI_RESET}")

        try:
            # full_get=True asks the node for all current values, not just the
            # properties that changed since the last poll — most useful for an
            # interactive one-shot inspection.
            result = await self.gateway.poll_node(node, full_get=True)
            print(f"{ANSI_FG_GREEN}✓ Poll complete{ANSI_RESET}")

            if result:
                _deep_merge_feature_data(self.node_features.setdefault(node.mac, {}), result)
                print(f"\n{ANSI_FG_CYAN}Reported this poll:{ANSI_RESET}")
                for fs_name, fs_data in result.items():
                    print(f"  {fs_name}: {json.dumps(fs_data, default=str)}")
            else:
                print(f"{ANSI_FG_YELLOW}No feature set data returned{ANSI_RESET}")

        except Exception as e:
            print(f"{ANSI_FG_RED}✗ Poll failed: {e}{ANSI_RESET}")

    async def manual_advertise(self) -> None:
        """Manually send one advertisement."""
        print(f"\n{ANSI_FG_CYAN}Sending advertisement to {self.gateway.multicast_address}...{ANSI_RESET}")
        try:
            await self.gateway.advertise_once()
            print(f"{ANSI_FG_GREEN}✓ Advertisement sent{ANSI_RESET}")
        except Exception as e:
            print(f"{ANSI_FG_RED}✗ Advertisement failed: {e}{ANSI_RESET}")

    async def run(self) -> None:
        """Main CLI loop with non-blocking input."""
        # Start background tasks
        await self.start_background_tasks()

        try:
            while self.running:
                self.print_menu()

                try:
                    choice = (await async_input("Enter command: ")).strip()

                    if choice == '1':
                        await self.toggle_polling()
                    elif choice == '2':
                        await self.toggle_advertising()
                    elif choice == '3':
                        self.show_nodes()
                    elif choice == '4':
                        self.show_poll_stats()
                    elif choice == '5':
                        await self.show_node_features()
                    elif choice == '6':
                        await self.set_desired_props()
                    elif choice == '7':
                        await self.send_rpc()
                    elif choice == '8':
                        await self.manual_poll_node()
                    elif choice == '9':
                        await self.manual_advertise()
                    elif choice == '0':
                        print(f"\n{ANSI_FG_CYAN}Shutting down...{ANSI_RESET}")
                        self.running = False
                    else:
                        print(f"{ANSI_FG_RED}✗ Invalid command{ANSI_RESET}")

                    if self.running and choice not in ['3', '4']:  # Don't pause after showing nodes or stats
                        await async_input("\nPress Enter to continue...")

                except KeyboardInterrupt:
                    print(f"\n{ANSI_FG_CYAN}Shutting down...{ANSI_RESET}")
                    self.running = False

        finally:
            # Stop background tasks
            await self.stop_background_tasks()


async def main() -> None:
    """Stand up a bare mesh gateway and run the interactive CLI.

    This bootstrap is the standalone equivalent of the gateway-server's mesh
    startup: it opens the CoAP and UDP6 servers on the standard mesh ports and
    constructs a MeshGateway. With no sync-manager factory passed, the gateway
    creates a PropertySyncManager per node on its own — no database, no HTTP
    layer, no ingestion pipeline.
    """
    # Imported here, after the mesh slice above: the core's sync managers import
    # the mesh package, which imports them back, so the mesh goes first.
    from src.core.devices.use_cases.property_sync_manager import MeshCompatSyncManager, PropertySyncManager

    log.info("Starting Gateway Test CLI...")

    coap_rpc = await CoAPRPC.create_server(bind=("::", COAP_PORT))
    udp_rpc = await UDP6RPC.create_server(bind=("::", REGISTER_PORT))
    multicast_addr = f"[{ALL_NODES}]:{ADVERTISE_PORT}"

    # The gateway requires a per-node property-sync-manager factory before any
    # node can register. The gateway server wires this to
    # CommandsManager.create_mesh_sync_manager; here we mirror it with a standalone
    # PropertySyncManager (no audit-event/error-store ports) wrapped in the
    # mesh-compat adapter the TransportNodeProxy expects. node_status_ref is
    # None — the gateway passes None at call time, matching production.
    def make_sync_manager(node_mac: str, node_status_ref: Any) -> MeshCompatSyncManager:
        return MeshCompatSyncManager(PropertySyncManager(node_mac), node_status_ref)

    gateway = MeshGateway(
        coap_rpc, udp_rpc, multicast_addr, sync_manager_factory=make_sync_manager
    )

    # No boot-recovery phase here: release the gate that blocks recurring
    # advertisements after the first one at once.
    gateway.signal_advertise_ready()

    print(f"{ANSI_FG_GREEN}✓ Mesh gateway ready{ANSI_RESET}")
    print(
        f"  CoAP :{COAP_PORT}  |  registration :{REGISTER_PORT}  |  "
        f"advertise → {multicast_addr}"
    )

    cli = GatewayTestCLI(gateway)
    gateway.register_update_callback(cli.on_node_update)

    try:
        await cli.run()
    finally:
        gateway.unregister_update_callback(cli.on_node_update)
        await coap_rpc.shutdown()
        await udp_rpc.shutdown()

    print(f"{ANSI_FG_GREEN}✓ Gateway shutdown complete{ANSI_RESET}")


def run() -> None:
    """Entry point for `uv run gateway-cli`."""
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(message)s")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nShutdown complete.")


if __name__ == "__main__":
    run()
