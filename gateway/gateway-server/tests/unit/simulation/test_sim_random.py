# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The simulation's generator must be reproducible, and only it may be used.

Two claims are pinned here. The first is that a fresh sequence repeats: the
whole point of `reseed_simulation` is that a test file sees the same draws no
matter how many polls ran before it. The second is that no module in the
simulation layer has quietly gone back to the `random` module's global
instance — that instance is seeded from OS entropy, so a single call site using
it puts run-to-run variance back into every reading downstream of it.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from src.simulation.sim_random import DEFAULT_SIM_SEED, reseed_simulation, sim_rng

SIMULATION_ROOT = Path(__file__).resolve().parents[3] / "src" / "simulation"

# The generator's own module is where `random` is legitimately imported. The
# multicast decoder's SIL test builds a separately seeded `random.Random` per
# case, so each loss pattern is reproducible on its own and never touches the
# global instance.
_ALLOWED = {
    SIMULATION_ROOT / "sim_random.py",
    SIMULATION_ROOT / "firmware_sil" / "tests" / "test_mfota_sil.py",
}


def _draw(n: int = 8) -> list[float]:
    return [sim_rng.random() for _ in range(n)]


@pytest.mark.unit
def test_reseed_reproduces_the_same_sequence() -> None:
    reseed_simulation()
    first = _draw()
    reseed_simulation()
    assert _draw() == first


@pytest.mark.unit
def test_reseed_accepts_an_explicit_seed() -> None:
    reseed_simulation(1234)
    first = _draw()
    reseed_simulation(1234)
    assert _draw() == first

    reseed_simulation(DEFAULT_SIM_SEED)
    assert _draw() != first


@pytest.mark.unit
def test_no_simulation_module_draws_from_the_global_generator() -> None:
    offenders: list[str] = []
    for path in SIMULATION_ROOT.rglob("*.py"):
        if path in _ALLOWED:
            continue
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import) and any(a.name == "random" for a in node.names):
                offenders.append(f"{path.relative_to(SIMULATION_ROOT)}: import random")
            elif isinstance(node, ast.ImportFrom) and node.module == "random":
                offenders.append(f"{path.relative_to(SIMULATION_ROOT)}: from random import ...")
    assert not offenders, "draw from `sim_rng` instead:\n  " + "\n  ".join(offenders)


@pytest.mark.unit
def test_a_named_stream_repeats_and_leaves_the_shared_generator_alone() -> None:
    from src.simulation.sim_random import sim_stream

    before = sim_rng.getstate()
    first = [sim_stream("probe").random(), sim_stream("probe").random()]
    stream = sim_stream("probe")
    draws = [stream.random() for _ in range(8)]

    assert first[0] == first[1] == draws[0], "one name, one sequence"
    assert len(set(draws)) == 8, "a stream moves on as it is drawn from"
    other = sim_stream("other")
    assert [other.random() for _ in range(8)] != draws, "two names, two sequences"
    assert sim_rng.getstate() == before, "a named stream never draws from the shared one"
