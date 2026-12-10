# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every device view-model field has a change class, and every class entry names a field.

The view-model cache decides whether a rebuild changed a device by comparing the
VM less its ``REQUEST_TIME`` fields, and fleet answers memoize on that decision.
A field nobody classified is a field nobody decided about: left in the key when
it moves with the clock, every poll counts as a change; dropped from it when it
is real, a change goes unserved. This walks the schemas of the variants a
product composes (the core's fallback and each pack's ``view_model_variants``;
computed fields included, through optionals, lists and unions) and holds the
registry composed from the same packs equal to what it finds, both ways. It
runs for the packs this process tests with and for the reference
application's.
"""

from __future__ import annotations

import types
import typing
from typing import Any, Union

import pytest
from pydantic import BaseModel

from src.core.devices.rules.node_view_model_types import GenericNodeViewModel
from src.core.devices.rules.vm_field_classes import ChangeClass, VmFieldClasses
from src.core.shared.state_chain_key import VOLATILE_STATE_CHAIN_FIELDS
from tests._products import default_test_packs

if typing.TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from src.composition.contract import PackRegistration

pytestmark = pytest.mark.unit

REGISTRY = "src/core/devices/rules/vm_field_classes.py (shared fields) or the pack's vm_field_classes"


def _demo_packs() -> tuple[PackRegistration, ...]:
    from src.composition.demo import packs

    return tuple(packs())


@pytest.fixture(params=[default_test_packs, _demo_packs], ids=["test-product", "reference-application"])
def packs(request: pytest.FixtureRequest) -> tuple[PackRegistration, ...]:
    return tuple(request.param())


def _composed(packs: Sequence[PackRegistration]) -> Mapping[str, ChangeClass]:
    registry = VmFieldClasses()
    registry.install(item for pack in packs for item in pack.vm_field_classes.items())
    return registry.field_classes


def _models_in(annotation: Any) -> list[type[BaseModel]]:
    """The pydantic models an annotation can hold, through Optional, list, Union and Annotated."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    origin = typing.get_origin(annotation)
    if origin is None:
        return []
    if origin is typing.Annotated:
        return _models_in(typing.get_args(annotation)[0])
    models: list[type[BaseModel]] = []
    for arg in typing.get_args(annotation):
        models.extend(_models_in(arg))
    return models


def _is_list(annotation: Any) -> bool:
    origin = typing.get_origin(annotation)
    if origin is typing.Annotated:
        return _is_list(typing.get_args(annotation)[0])
    if origin in (Union, types.UnionType):
        return any(_is_list(a) for a in typing.get_args(annotation))
    return origin is list


def _fields(model: type[BaseModel]) -> list[tuple[str, Any]]:
    out = [(f.serialization_alias or f.alias or name, f.annotation) for name, f in model.model_fields.items()]
    out += [(cf.alias or name, cf.return_type) for name, cf in model.model_computed_fields.items()]
    return out


def _walk(model: type[BaseModel], prefix: str, nodes: set[str], leaves: set[str]) -> None:
    for alias, annotation in _fields(model):
        models = _models_in(annotation)
        # A list of sub-models is walked into as `field[]`; a list of scalars is one leaf.
        path = f"{prefix}{alias}{'[]' if models and _is_list(annotation) else ''}"
        nodes.add(path)
        if not models:
            leaves.add(path)
        for sub in models:
            _walk(sub, f"{path}.", nodes, leaves)


def _schema_paths(packs: Sequence[PackRegistration]) -> tuple[set[str], set[str]]:
    """Every path in any variant (``nodes``) and the ones that hold no sub-model (``leaves``)."""
    nodes: set[str] = set()
    leaves: set[str] = set()
    for variant in (GenericNodeViewModel, *(v for pack in packs for v in pack.view_model_variants)):
        _walk(variant, "", nodes, leaves)
    return nodes, leaves


def _classified(path: str, classes: Mapping[str, ChangeClass]) -> bool:
    """A path is classified by its own entry or by an entry for a sub-model above it."""
    parts = path.split(".")
    return any(".".join(parts[:i]) in classes for i in range(1, len(parts) + 1))


def test_every_view_model_field_has_a_change_class(packs: tuple[PackRegistration, ...]) -> None:
    _, leaves = _schema_paths(packs)
    classes = _composed(packs)
    missing = sorted(p for p in leaves if not _classified(p, classes))
    assert not missing, "\n".join(
        f"VM field `{p}` has no change class. Add it to {REGISTRY} as one of:\n"
        "  STABLE              changes only when the device's state changes (most fields)\n"
        "  VOLATILE_AT_SOURCE  device-reported, moves on most polls (RSSI, battery, angles)\n"
        "  REQUEST_TIME        from the gateway clock or poll timing; out of the change key"
        for p in missing
    )


def test_every_class_entry_names_a_view_model_field(packs: tuple[PackRegistration, ...]) -> None:
    nodes, _ = _schema_paths(packs)
    stale = sorted(set(_composed(packs)) - nodes)
    assert not stale, f"{REGISTRY} classifies paths no view model has: {stale}"


def test_no_entry_is_shadowed_by_a_sub_model_entry_above_it(packs: tuple[PackRegistration, ...]) -> None:
    """An entry under a classified sub-model would read as a decision and change nothing."""
    classes = _composed(packs)
    shadowed = sorted(
        path for path in classes if any(".".join(path.split(".")[:i]) in classes for i in range(1, path.count(".") + 1))
    )
    assert not shadowed, shadowed


def test_the_state_chain_countdowns_agree_with_the_chain_projection(packs: tuple[PackRegistration, ...]) -> None:
    """The chain projection, shared with the packs' caches, drops countdowns by name.

    It must drop every chain field this registry calls REQUEST_TIME, and every
    schema field it drops (the core's countdowns and the packs' per-poll
    values) must be REQUEST_TIME here, or the two disagree about what a change
    is.
    """
    classes = _composed(packs)
    chain_paths = {p for p in classes if ".stateChain." in f".{p}"}
    request_time = {p.rsplit(".", 1)[-1] for p in chain_paths if classes[p] is ChangeClass.REQUEST_TIME}
    projected = VOLATILE_STATE_CHAIN_FIELDS.union(*(pack.volatile_state_chain_fields for pack in packs))
    dropped = {p.rsplit(".", 1)[-1] for p in chain_paths if p.rsplit(".", 1)[-1] in projected}
    assert request_time == dropped


def test_the_state_chain_is_never_stripped_whole(packs: tuple[PackRegistration, ...]) -> None:
    """A chain-only transition has to count as a change; only its countdowns may go."""
    for path, cls in _composed(packs).items():
        assert cls is not ChangeClass.REQUEST_TIME or not path.endswith("stateChain"), path
