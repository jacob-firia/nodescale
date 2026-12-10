# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Simulation-tier unit-test fixtures.

Mock-node templates are not registered as an import side
effect of ``NodeFactory`` — ``register_template`` is the only registration path,
driven by ``NodeFactory.compose`` (the mock-node analogue of
``model_registry.register_models``). The factory builds no node before a product
is composed, so these unit tests, which build nodes directly through it, get
The default test product's registry composed before each test.

This autouse fixture recomposes that process-global class-level registry around
every simulation unit test so no composition (e.g. a test that re-composes the
*demo* registry via ``compose(packs=[])``) leaks into the next test —
the "registration hook must run before any test fixture builds a node" ordering
risk.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture(autouse=True)
def _mock_template_registry() -> Iterator[None]:
    """Isolate the mock-template registry per test: the default test product's, freshly composed."""
    from src.simulation.mock.scenarios.factory import NodeFactory
    from tests._products import default_test_packs

    NodeFactory.compose(packs=default_test_packs())
    yield
    NodeFactory.reset_templates()
