# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Golden-master tier: the determinism settings every golden capture shares.

The golden tier characterizes the full observable surface of a
populated, exercised fleet — a determinism-first variant of the e2e harness:

- ``use_test_clock=True`` — fixed epoch 1_700_000_000, advanced only by
  scripted ``advance_time*`` calls (src/core/shared/clock.py).
- Each product's golden pins its own committed scenario (the reference
  application's is ``demo_default``).
- Global RNG seeded once per session.

Env pinning is the e2e ``_ENV_OVERRIDES`` table (tests/e2e/conftest.py —
MESH_AUTO_START_LOOPS=false, DEV_ENABLE_DEV_ENDPOINTS=true, DB_URL=sqlite://,
mesh ports 2113/5683), applied by ``E2EHarness.start()`` itself and restored on
shutdown — not duplicated here.
"""

from __future__ import annotations

import os
import random

# Pin mesh ports to defaults BEFORE importing anything that pulls in mesh
# modules (same rationale as tests/e2e/conftest.py: base_node.py caches the
# registration port from MESH_UDP_PORT at import time).
os.environ["MESH_UDP_PORT"] = "2113"
os.environ["MESH_COAP_PORT"] = "5683"

import pytest


@pytest.fixture(scope="session", autouse=True)
def _seed_rng() -> None:
    """Seed the global RNG at session start.

    The global ``random`` instance feeds whatever draws from it during a
    capture; a fixed seed plus the capture driver's serialized polls make the
    consumption order stable.
    """
    random.seed(0)
