# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The composition root takes the last-broadcast store from the packs.

The mesh advertisement is seeded from the last fleet broadcast word before
any lifespan service runs. The word is kept by a pack (beside that pack's own
settings), so the core asks the packs for the store and, when
none keeps one, reads "no record" and seeds 0.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.composition.advertisement import composed_broadcast_state
from src.composition.contract import PackRegistration
from src.composition.demo import demo_registration

pytestmark = pytest.mark.unit


def _session_factory() -> Any:
    raise AssertionError("the null store opens no session")


def test_a_product_whose_packs_keep_no_broadcast_reads_no_record() -> None:
    repo = composed_broadcast_state([PackRegistration(id="core")], _session_factory)
    assert repo.get_last_broadcast() is None
    assert repo.set_last_broadcast(word=1, source_kind="system") is None
    assert repo.get_last_broadcast() is None


def test_the_reference_application_keeps_no_broadcast() -> None:
    assert demo_registration().broadcast_state is None


def test_the_first_pack_that_keeps_one_builds_it_from_the_session_factory() -> None:
    built: list[Any] = []

    def keeper(name: str) -> Any:
        def build(session_factory: Any) -> Any:
            built.append((name, session_factory))
            return name

        return build

    packs = [
        PackRegistration(id="core"),
        PackRegistration(id="first", broadcast_state=keeper("first")),
        PackRegistration(id="second", broadcast_state=keeper("second")),
    ]
    assert composed_broadcast_state(packs, _session_factory) == "first"
    assert built == [("first", _session_factory)]
