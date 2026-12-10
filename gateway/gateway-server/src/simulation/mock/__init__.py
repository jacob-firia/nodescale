# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MockNet - Simulated IoT network for testing.

This module provides a scalable mock network infrastructure with:
- HTTP control plane for node manipulation
- Scenario-based configuration via YAML
- Support for 600+ nodes
"""

from src.simulation.mock.network import MockNetwork

__all__ = ["MockNetwork"]
