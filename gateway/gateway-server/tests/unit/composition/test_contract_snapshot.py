# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The pack contract keeps its stable fields: none is removed or retyped unnoticed.

``src/composition/contract_snapshot.json`` records every field of
``PackRegistration``, ``PackServices``, ``DeviceKind``, ``KindFlag``, ``DeviceTypeRegistration``,
``AlarmCatalogEntry``, ``WritePolicy``, ``FeatureSetFields``, ``TagTypeAction``,
``LibraryKind`` and ``PackViewInputs`` with its type and a stability label.
A stable field is a promise to every pack: removing or retyping one breaks
packs maintained outside this repository, so it takes a deliberate, announced
breaking change and an edit of the snapshot. An experimental field may still change. A new field is optional (it
has a default, so no existing pack breaks) and starts experimental. A class
the core builds and a pack only reads (``PackViewInputs``) may gain a field
with no default: no pack constructs one, so none breaks.

``UPDATE_SNAPSHOTS=1`` records new fields as experimental and refreshes the
types of experimental ones; it refuses to drop or retype a stable field.

The SDK's ``pack-contract.md`` labels each field for pack authors; it must say
what the snapshot says.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from src.composition.contract import PackRegistration, PackServices
from src.core.alarms.catalog import AlarmCatalogEntry
from src.core.asset_tags.tag_types import TagTypeAction
from src.core.devices.aggregate.kind_registration import DeviceTypeRegistration
from src.core.devices.rules.device_classification import DeviceKind, KindFlag
from src.core.devices.rules.feature_set_fields import FeatureSetFields
from src.core.devices.rules.pack_view_builders import PackViewInputs
from src.core.devices.rules.write_policies import WritePolicy
from src.core.firmware.rules.library_kinds import LibraryKind

pytestmark = pytest.mark.unit

GATEWAY = Path(__file__).resolve().parents[3]
SNAPSHOT = GATEWAY / "src" / "composition" / "contract_snapshot.json"
PAGE = GATEWAY.parents[1] / "firmware" / "python" / "sdk" / "src" / "nodescale_sdk" / "pack-contract.md"
CLASSES: dict[str, type[Any]] = {
    "PackRegistration": PackRegistration,
    "PackServices": PackServices,
    "DeviceKind": DeviceKind,
    "KindFlag": KindFlag,
    "DeviceTypeRegistration": DeviceTypeRegistration,
    "AlarmCatalogEntry": AlarmCatalogEntry,
    "WritePolicy": WritePolicy,
    "FeatureSetFields": FeatureSetFields,
    "TagTypeAction": TagTypeAction,
    "LibraryKind": LibraryKind,
    "PackViewInputs": PackViewInputs,
}
#: Classes the core builds and hands a pack to read: a pack never constructs one.
BUILT_BY_CORE = {"PackViewInputs"}
LABELS = {"stable", "experimental"}


def _fields(cls: type[Any]) -> dict[str, dataclasses.Field[Any]]:
    return {f.name: f for f in dataclasses.fields(cls)}


def _has_default(f: dataclasses.Field[Any]) -> bool:
    return f.default is not dataclasses.MISSING or f.default_factory is not dataclasses.MISSING


def contract_drift(recorded: dict[str, dict[str, str]], cls: type[Any], *, built_by_core: bool = False) -> list[str]:
    """What breaks the contract: a stable field gone or retyped, an unlabelled field,
    or a new field a pack would have to set (``built_by_core``: no pack sets any)."""
    now = _fields(cls)
    problems: list[str] = []
    for name, entry in recorded.items():
        if entry["label"] != "stable":
            continue
        if name not in now:
            problems.append(f"{cls.__name__}.{name} is stable and was removed")
        elif str(now[name].type) != entry["type"]:
            problems.append(f"{cls.__name__}.{name} is stable and was retyped: {entry['type']} -> {now[name].type}")
    for name, f in now.items():
        if name not in recorded:
            problems.append(f"{cls.__name__}.{name} has no label in the contract snapshot")
        elif recorded[name]["label"] == "experimental" and not built_by_core and not _has_default(f):
            problems.append(f"{cls.__name__}.{name} is new and has no default; a new field is optional")
    return problems


def _snapshot() -> dict[str, Any]:
    return json.loads(SNAPSHOT.read_text())


@pytest.mark.parametrize("name", list(CLASSES))
def test_the_contract_keeps_its_stable_fields(name: str) -> None:
    recorded = _snapshot()[name]
    built_by_core = name in BUILT_BY_CORE
    if os.environ.get("UPDATE_SNAPSHOTS"):
        drift = [p for p in contract_drift(recorded, CLASSES[name], built_by_core=built_by_core) if "is stable" in p]
        assert drift == [], "a stable field cannot be updated away; it needs a deliberate, announced breaking change"
        now = _fields(CLASSES[name])
        snapshot = _snapshot()
        snapshot[name] = {
            n: {"type": str(f.type), "label": recorded.get(n, {}).get("label", "experimental")} for n, f in now.items()
        }
        SNAPSHOT.write_text(json.dumps(snapshot, indent=2) + "\n")
        pytest.skip(f"{name} recorded in {SNAPSHOT.name}")
    assert contract_drift(recorded, CLASSES[name], built_by_core=built_by_core) == []
    # Every recorded field still exists with its recorded type: the snapshot is current.
    assert {n: str(f.type) for n, f in _fields(CLASSES[name]).items()} == {n: e["type"] for n, e in recorded.items()}


def test_every_label_is_one_of_two() -> None:
    for name in CLASSES:
        assert {e["label"] for e in _snapshot()[name].values()} <= LABELS


def test_the_page_labels_every_field_as_the_snapshot_does() -> None:
    rows = re.findall(r"^\| `(" + "|".join(CLASSES) + r")\.(\w+)` \| (\w+) \|", PAGE.read_text(), flags=re.MULTILINE)
    on_page: dict[tuple[str, str], list[str]] = {}
    for cls, name, label in rows:
        on_page.setdefault((cls, name), []).append(label)
    recorded = {(cls, n): [e["label"]] for cls in CLASSES for n, e in _snapshot()[cls].items()}
    assert on_page == recorded


# The checker itself, on planted contracts.


@dataclass(frozen=True)
class _Before:
    id: str
    routers: tuple[Any, ...] = ()


_RECORDED = {"id": {"type": "str", "label": "stable"}, "routers": {"type": "tuple[Any, ...]", "label": "stable"}}


def test_a_removed_stable_field_fails() -> None:
    @dataclass(frozen=True)
    class Removed:
        id: str

    assert contract_drift(_RECORDED, Removed) == ["Removed.routers is stable and was removed"]


def test_a_retyped_stable_field_fails() -> None:
    @dataclass(frozen=True)
    class Retyped:
        id: str
        routers: list[Any] = field(default_factory=list)

    assert contract_drift(_RECORDED, Retyped) == [
        "Retyped.routers is stable and was retyped: tuple[Any, ...] -> list[Any]"
    ]


def test_an_added_optional_experimental_field_passes() -> None:
    @dataclass(frozen=True)
    class Added:
        id: str
        routers: tuple[Any, ...] = ()
        gizmos: tuple[str, ...] = ()

    recorded = {**_RECORDED, "gizmos": {"type": "tuple[str, ...]", "label": "experimental"}}
    assert contract_drift(_RECORDED, _Before) == []
    assert contract_drift(recorded, Added) == []
    assert contract_drift(_RECORDED, Added) == ["Added.gizmos has no label in the contract snapshot"]


def test_a_new_field_with_no_default_fails_unless_the_core_builds_the_class() -> None:
    @dataclass(frozen=True)
    class Required:
        id: str
        gizmos: tuple[str, ...]  # planted: a field a pack would have to set
        routers: tuple[Any, ...] = ()

    recorded = {**_RECORDED, "gizmos": {"type": "tuple[str, ...]", "label": "experimental"}}
    assert contract_drift(recorded, Required) == ["Required.gizmos is new and has no default; a new field is optional"]
    assert contract_drift(recorded, Required, built_by_core=True) == []


def test_migrations_is_experimental_until_a_pack_has_run_one() -> None:
    assert _snapshot()["PackRegistration"]["migrations"]["label"] == "experimental"
