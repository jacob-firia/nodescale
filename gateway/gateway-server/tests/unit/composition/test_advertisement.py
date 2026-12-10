# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The advertisement's word and gate: a pack's provider and its hold on the gate, or the core's defaults."""

from __future__ import annotations

from typing import Any

import pytest

from src.composition.advertisement import composed_broadcast_status, hand_over_advertise_gate, open_advertise_gate
from src.composition.contract import PackRegistration, PackServices
from src.composition.errors import PackConflictError
from src.mesh.broadcast_status import NullBroadcastStatusProvider

pytestmark = pytest.mark.unit


class _Store:
    def __init__(self, record: dict[str, Any] | None) -> None:
        self._record = record

    def get_last_broadcast(self) -> dict[str, Any] | None:
        return self._record


class _Word:
    def __init__(self, seed: int) -> None:
        self.seed = seed

    def current_status_word(self) -> int:
        return self.seed


def test_without_a_pack_provider_every_advert_carries_zero() -> None:
    provider = composed_broadcast_status([PackRegistration(id="a")], _Store({"word": 7}))
    assert isinstance(provider, NullBroadcastStatusProvider)
    assert provider.current_status_word() == 0


def test_the_pack_provider_starts_from_the_last_word_broadcast() -> None:
    packs = [PackRegistration(id="a"), PackRegistration(id="b", broadcast_status_provider=_Word)]
    provider = composed_broadcast_status(packs, _Store({"word": 0x0074}))
    assert isinstance(provider, _Word)
    assert provider.current_status_word() == 0x0074


@pytest.mark.parametrize("record", [None, {}, {"word": None}])
def test_no_record_of_a_broadcast_seeds_zero(record: dict[str, Any] | None) -> None:
    packs = [PackRegistration(id="b", broadcast_status_provider=_Word)]
    assert composed_broadcast_status(packs, _Store(record)).current_status_word() == 0


class _Gateway:
    def __init__(self) -> None:
        self.opened = 0

    def signal_advertise_ready(self) -> None:
        self.opened += 1


class _Mesh:
    def __init__(self) -> None:
        self.gateway = _Gateway()


def test_with_no_pack_holding_the_gate_the_core_opens_it() -> None:
    mesh = _Mesh()
    hand_over_advertise_gate([("a", PackServices())], mesh)
    assert mesh.gateway.opened == 1


def test_the_holder_is_handed_the_mesh_and_the_core_leaves_the_gate_to_it() -> None:
    mesh = _Mesh()
    handed: list[Any] = []
    hand_over_advertise_gate([("a", PackServices()), ("b", PackServices(advertise_gate=handed.append))], mesh)
    assert handed == [mesh]
    assert mesh.gateway.opened == 0


def test_a_holder_that_raises_gets_the_gate_opened_for_it() -> None:
    def broken(_mesh: Any) -> None:
        raise RuntimeError("boom")

    mesh = _Mesh()
    hand_over_advertise_gate([("a", PackServices(advertise_gate=broken))], mesh)
    assert mesh.gateway.opened == 1


def test_two_packs_holding_the_gate_stop_startup() -> None:
    built = [("a", PackServices(advertise_gate=print)), ("b", PackServices(advertise_gate=print))]
    with pytest.raises(PackConflictError, match="advertise_gate is held by a and b"):
        hand_over_advertise_gate(built, _Mesh())


def test_opening_the_gate_with_no_gateway_does_nothing() -> None:
    open_advertise_gate(None)
    open_advertise_gate(object())
