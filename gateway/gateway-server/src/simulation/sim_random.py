# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The simulation layer's own random-number source.

Every jittered value the mock fleet produces — battery voltages, RSSI, LED
states, accelerometer noise, per-poll response delays — exists to make the
simulation *look* like hardware. None of it is meant to make two runs of the
same test suite disagree, which is what drawing from the ``random`` module's
global instance does: that instance is seeded from the OS entropy pool at
interpreter start, so a value read by a test is a different value on the next
run.

Drawing from a private, explicitly-seeded generator keeps the jitter and drops
the irreproducibility. Set ``DEV_SIM_SEED`` to change the sequence (any int);
set it to ``random`` to opt back into entropy seeding when you specifically
want to shake a suite for hidden order-dependence.

Import the instance, never the module's functions::

    from src.simulation.sim_random import sim_rng
    voltage = round(sim_rng.uniform(24.0, 27.5), 2)
"""

from __future__ import annotations

import os
import random

__all__ = ["DEFAULT_SIM_SEED", "reseed_simulation", "sim_rng", "sim_stream"]

DEFAULT_SIM_SEED = 0xC0FFEE


def _initial_seed() -> int | None:
    """Read ``DEV_SIM_SEED``; ``None`` means "seed from entropy"."""
    raw = os.environ.get("DEV_SIM_SEED", "").strip()
    if not raw:
        return DEFAULT_SIM_SEED
    if raw.lower() == "random":
        return None
    try:
        return int(raw, 0)
    except ValueError:
        return DEFAULT_SIM_SEED


sim_rng = random.Random(_initial_seed())
"""The simulation's generator. Shared by every mock node."""


def reseed_simulation(seed: int | None = None) -> None:
    """Restart the sequence, so a reset returns the fleet to the same draws.

    ``None`` re-reads ``DEV_SIM_SEED``. Passing an explicit seed is for tests
    that want to pin a specific sequence regardless of the environment.
    """
    sim_rng.seed(_initial_seed() if seed is None else seed)


def sim_stream(name: str) -> random.Random:
    """A generator of its own for one consumer, seeded from ``DEV_SIM_SEED`` and ``name``.

    For a consumer whose number of draws follows the wall clock rather than the
    test -- a node that measures once a simulated second, say. Drawing from
    ``sim_rng`` would let that count shift every later draw in the fleet, so a
    seeded lossy link would eat different polls from one run to the next. A
    named stream repeats for the same seed and name and never touches
    ``sim_rng``; ``reseed_simulation`` does not restart it, so a consumer
    that wants a fresh sequence asks for its stream again.
    """
    seed = _initial_seed()
    return random.Random(f"{seed}:{name}") if seed is not None else random.Random()
