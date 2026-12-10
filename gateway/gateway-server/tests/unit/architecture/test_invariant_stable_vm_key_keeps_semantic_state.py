# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture invariant: _stable_vm_key must NOT wholesale-strip the state chain.

Removing state_chain entirely from the emit-diff key would silently drop
chain-only state transitions. So state_chain/stateChain must not be in the
set of fields the cache removes whole (``time_volatile_fields``, derived
from the field change-class registry), and the semantic-projection helper must exist.
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_SRC = Path(__file__).resolve().parents[3] / "src"

pytestmark = pytest.mark.unit

_CACHE_FILE = REPO_SRC / "core/devices/aggregate/view_model_cache.py"
_CHAIN_KEY_FILE = REPO_SRC / "core/shared/state_chain_key.py"


def test_state_chain_not_in_wholesale_time_volatile_set() -> None:
    from src.core.devices.aggregate.view_model_cache import time_volatile_fields

    stripped = time_volatile_fields()
    assert (
        "state_chain" not in stripped
    ), "state_chain must not be wholesale-stripped — project it via semantic_state_chain instead."
    assert (
        "stateChain" not in stripped
    ), "stateChain must not be wholesale-stripped — project it via semantic_state_chain instead."


def test_semantic_state_chain_helper_exists() -> None:
    assert "def semantic_state_chain" in _CHAIN_KEY_FILE.read_text(), (
        "the semantic_state_chain projection is required; "
        "without it the diff gate cannot detect chain-only transitions."
    )


def test_the_view_model_cache_keys_its_chain_on_the_one_projection() -> None:
    """A cache with its own list of countdown fields falls behind the chain builders."""
    assert "semantic_state_chain" in _CACHE_FILE.read_text(), _CACHE_FILE.name
