#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Run MockNet with HTTP control plane.

Usage:
    GATEWAY_PRODUCT=demo python -m src.cli.mocknet.run -s demo_scale  # Product from the environment
    python -m src.cli.mocknet.run --product demo --scenario demo_default
    python -m src.cli.mocknet.run --list --product demo  # List a product's scenarios

``--product`` (or ``GATEWAY_PRODUCT``) names the product whose mock-node
templates the fleet is built from: the core's, plus its packs'.

(Or, after `uv pip install -e .`, the same as `gw-mocknet ...`.)

MockNet infrastructure:
- Scenario-based configuration (YAML files in src/simulation/mock/scenarios/builtin/
  and in each composed pack's mock_scenarios folder)
- HTTP control plane on DEV_MOCKNET_CONTROL_PORT (8888 when unset)
- Support for 600+ nodes
- FastAPI docs at http://localhost:<control port>/docs
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
log = logging.getLogger(__name__)


def _default_control_port() -> int:
    """The control-plane port from a developer's .env, or the default.

    A developer running several gateways side by side gives each offset dev
    ports, with the mocknet control port in the environment as
    ``DEV_MOCKNET_CONTROL_PORT``. The in-process MockNet reads it through
    Settings, and this standalone runner reads the same variable, so a second
    ``gw-mocknet`` does not bind the same 8888 as the first and die with
    EADDRINUSE. Reading the same variable keeps the two entry points on one
    source of truth.

    ``MOCKNET_CONTROL_PORT`` is accepted as a fallback name for the same port.
    """
    for var in ("DEV_MOCKNET_CONTROL_PORT", "MOCKNET_CONTROL_PORT"):
        raw = os.environ.get(var, "").strip()
        if raw:
            try:
                return int(raw)
            except ValueError:
                log.warning("%s=%r is not an integer; falling back to 8888", var, raw)
    return 8888


async def _run_network(product: str, scenario: str, port: int) -> None:
    """Run MockNet with specified scenario.

    Args:
        product: The catalog product whose mock-node templates build the fleet.
        scenario: Scenario name to load.
        port: HTTP control plane port.
    """
    from src.infrastructure.config.products import product_packs

    # The packs first: importing them registers their data-model fragments,
    # which must happen before the mock modules below first read the model.
    packs = product_packs(product)

    from src.simulation.mock.network import MockNetwork
    from src.simulation.mock.scenarios.factory import NodeFactory

    NodeFactory.compose(packs=packs)

    network = MockNetwork(default_scenario=scenario)

    try:
        log.info(f"Starting MockNet on port {port} with scenario '{scenario}'")
        log.info(f"Control plane: http://localhost:{port}")
        log.info(f"API docs: http://localhost:{port}/docs")

        await network.start(control_port=port)

        # Keep running
        await asyncio.get_running_loop().create_future()

    except KeyboardInterrupt:
        log.info("Received shutdown signal")
    finally:
        await network.stop()
        log.info("MockNet stopped")


def list_scenarios(product: str | None) -> None:
    """List the scenarios a product can run: the core's and its packs'.

    With no product named, only the core's scenarios are listed.
    """
    from src.infrastructure.config.products import product_packs

    # The packs first: importing them registers their data-model fragments,
    # which must happen before the mock modules below first read the model.
    packs = product_packs(product) if product is not None else []

    from src.simulation.mock.scenarios.factory import NodeFactory
    from src.simulation.mock.scenarios.loader import ScenarioLoader

    NodeFactory.compose(packs=packs)
    loader = ScenarioLoader()
    scenarios = loader.list_scenarios()

    print("\nAvailable Scenarios:")
    print("-" * 60)
    for s in scenarios:
        status = "[builtin]" if s.source == "builtin" else "[custom]"
        print(f"  {s.name:25} {status:10} {s.node_count:4} nodes")
        if s.description:
            # First line of description
            desc_line = s.description.split("\n")[0][:50]
            print(f"    {desc_line}...")
    print()


def main() -> None:
    """Argparse entry point used by both ``python -m`` and the ``gw-mocknet`` console_script.

    A ``[project.scripts]`` entry runs it, so the package is always importable
    through the editable install and no ``sys.path`` handling is needed.
    """
    from src.infrastructure.config.products import product_ids

    parser = argparse.ArgumentParser(description="Run MockNet with HTTP control plane")
    parser.add_argument(
        "--product",
        choices=product_ids(),
        default=os.environ.get("GATEWAY_PRODUCT") or None,
        help="Product whose mock-node templates build the fleet (default: GATEWAY_PRODUCT)",
    )
    parser.add_argument(
        "--scenario",
        "-s",
        default="default",
        help="Scenario name (default: 'default')",
    )
    parser.add_argument(
        "--port",
        "-p",
        type=int,
        default=_default_control_port(),
        help="HTTP control plane port (default: DEV_MOCKNET_CONTROL_PORT, else 8888)",
    )
    parser.add_argument(
        "--list",
        "-l",
        action="store_true",
        help="List available scenarios and exit",
    )

    args = parser.parse_args()

    if args.list:
        list_scenarios(args.product)
        sys.exit(0)

    if args.product is None:
        parser.error("name the product: --product or GATEWAY_PRODUCT")

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_run_network(args.product, args.scenario, args.port))


if __name__ == "__main__":
    main()
