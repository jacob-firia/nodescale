# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A product serves the model its packs give a response's slot, or the core's."""

from __future__ import annotations

from typing import Optional

import pytest
from pydantic import BaseModel

from src.composition.contract import PackRegistration
from src.composition.response_models import composed_response_model


class _Core(BaseModel):
    a: int = 0
    b: int = 0


class _Subclass(_Core):
    extra: Optional[int] = None


class _SameFieldsReordered(BaseModel):
    a: int = 0
    extra: Optional[int] = None
    b: int = 0


class _Missing(BaseModel):
    a: int = 0


def test_with_no_pack_filling_the_slot_it_is_the_cores() -> None:
    packs = [PackRegistration(id="x"), PackRegistration(id="y", response_models={"gateway_settings": _Subclass})]

    assert composed_response_model(packs, "dashboard", _Core) is _Core


def test_a_packs_subclass_is_served() -> None:
    packs = [PackRegistration(id="x"), PackRegistration(id="y", response_models={"dashboard": _Subclass})]

    assert composed_response_model(packs, "dashboard", _Core) is _Subclass


def test_a_model_declaring_every_core_field_itself_is_served() -> None:
    packs = [PackRegistration(id="y", response_models={"dashboard": _SameFieldsReordered})]

    assert composed_response_model(packs, "dashboard", _Core) is _SameFieldsReordered


def test_a_model_that_drops_a_core_field_is_refused() -> None:
    packs = [PackRegistration(id="y", response_models={"dashboard": _Missing})]

    with pytest.raises(TypeError, match="lacks the core's _Core fields b"):
        composed_response_model(packs, "dashboard", _Core)


def test_a_slot_the_core_does_not_serve_is_refused() -> None:
    with pytest.raises(ValueError, match="no response model slot 'nowhere'"):
        composed_response_model([], "nowhere", _Core)
