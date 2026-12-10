# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Display hints for compiled feature sets, from each fragment's spec file.

A compiled set's units, ranges and enum labels come from the spec v1 document
its fragment names (``Fragment.spec``), the same format an application's bundle
carries. The reference application's envsns document is one file in three
places: the fragment's (the source), the envsensor application's spec.json and
the format's golden vector, held byte-equal here.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src.core.devices.schemas.advanced_schemas import FeatureSetOrigin
from src.core.devices.use_cases.queries.get_advanced_schema import LearnedSetView, get_advanced_schema
from src.mesh import features_desc
from src.mesh.compiled_specs import CompiledSpecError, compiled_set_hints, fragment_set_hints
from src.mesh.data_model import check_data_model
from src.mesh.features_desc import NODE_SET

FRAMEWORK = Path(__file__).resolve().parents[5]
SHARED = FRAMEWORK / "shared"


def _schema(*names: str, learned: dict[str, LearnedSetView] | None = None) -> Any:
    resolved = SimpleNamespace(feature_set_names=list(names))
    return get_advanced_schema(resolved, "node-1", learned)  # type: ignore[arg-type]


def _prop(fs: Any, name: str) -> Any:
    return next(p for p in fs.properties if p.name == name)


def test_a_compiled_set_gets_its_fragments_hints() -> None:
    envsns = _schema("envsns").feature_sets["envsns"]
    assert envsns.origin.kind == "compiled"
    assert envsns.hints is not None
    assert envsns.hints.label == "Environment"
    air = _prop(envsns, "air_temp")
    assert air.hints is not None
    assert (air.hints.label, air.hints.unit, air.hints.min, air.hints.max) == ("Air temperature", "°C", -40, 125)


def test_the_cores_own_sets_carry_hints_for_what_an_agent_reads() -> None:
    schema = _schema(NODE_SET, "pwr").feature_sets
    signal = _prop(schema[NODE_SET], "meshRssi").hints
    battery = _prop(schema["pwr"], "batSoc").hints
    assert signal is not None
    assert (signal.label, signal.unit) == ("Signal level", "dBm")
    assert battery is not None
    assert (battery.label, battery.unit, battery.min, battery.max) == ("Battery charge", "%", 0, 100)


def test_a_property_its_spec_leaves_out_has_no_hints() -> None:
    # The core's spec covers every node, pwr and tagctl property; it leaves the
    # Thread network set out, so its properties read without hints.
    assert _prop(_schema("thrdnet").feature_sets["thrdnet"], "rloc16").hints is None


def test_a_learned_set_still_cannot_take_a_compiled_sets_name() -> None:
    impostor = LearnedSetView(
        feature_set=SimpleNamespace(name="envsns", key=99, description="impostor", properties=[]),
        origin=FeatureSetOrigin(kind="learned"),
        hints={"label": "Impostor"},
    )
    envsns = _schema("envsns", learned={"envsns": impostor}).feature_sets["envsns"]
    assert envsns.origin.kind == "compiled"
    assert envsns.key == 64
    assert envsns.hints is not None
    assert envsns.hints.label == "Environment"


def test_the_envsns_document_is_one_file() -> None:
    # The demo pack's spec is the one file: the fragment beside it reads it
    # there, and the spec vector and the envsensor app's spec.json are links
    # to it, never copies.
    source = FRAMEWORK / "packs" / "demo" / "demo.spec.json"
    assert not source.is_symlink()
    assert Path(features_desc.DEMO_FRAGMENT.spec).resolve() == source.resolve()
    for place in (
        SHARED / "spec" / "vectors" / "envsns.spec.json",
        FRAMEWORK / "packs" / "demo" / "apps" / "envsensor" / "spec.json",
    ):
        assert place.is_symlink(), f"{place} is a copy, not a link"
        assert place.resolve() == source.resolve()


def _fragments_with_specs() -> list[Any]:
    return [f for f in features_desc.FRAGMENTS if f.spec is not None]


def _describable_sets(fragment: Any) -> set[str]:
    """The sets a fragment's spec may describe: its own."""
    return {fs.name for fs in fragment.feature_sets}


@pytest.mark.parametrize("fragment", _fragments_with_specs(), ids=lambda f: f.pack)
def test_every_fragments_spec_fits_its_sets(fragment: Any) -> None:
    hints = fragment_set_hints(fragment)
    assert hints, f"pack {fragment.pack}'s spec describes no set"
    assert set(hints) <= _describable_sets(fragment)


def test_the_core_and_the_reference_application_both_declare_a_spec() -> None:
    assert {"core", "demo"} <= {f.pack for f in _fragments_with_specs()}
    assert {NODE_SET, "pwr", "envsns"} <= set(compiled_set_hints())


def _broken(tmp_path: Path, doc: dict[str, Any]) -> Any:
    demo = next(f for f in features_desc.FRAGMENTS if f.pack == "demo")
    path = tmp_path / "broken.spec.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return dataclasses.replace(demo, spec=str(path))


def test_a_spec_naming_a_set_the_fragment_lacks_is_refused(tmp_path: Path) -> None:
    fragment = _broken(tmp_path, {"v": 1, "sets": {"nosuch": {"label": "No such set"}}})
    with pytest.raises(CompiledSpecError, match=r"pack demo's spec .*nosuch"):
        fragment_set_hints(fragment)


def test_a_spec_naming_a_property_key_the_set_lacks_is_refused(tmp_path: Path) -> None:
    fragment = _broken(tmp_path, {"v": 1, "sets": {"envsns": {"props": {"99": {"label": "Ghost"}}}}})
    with pytest.raises(CompiledSpecError, match="no property key 99"):
        fragment_set_hints(fragment)


def test_a_spec_making_a_read_only_property_writable_is_refused(tmp_path: Path) -> None:
    fragment = _broken(tmp_path, {"v": 1, "sets": {"envsns": {"props": {"1": {"writable": True}}}}})
    with pytest.raises(CompiledSpecError, match="read-only"):
        fragment_set_hints(fragment)


def test_a_missing_spec_file_is_refused(tmp_path: Path) -> None:
    demo = next(f for f in features_desc.FRAGMENTS if f.pack == "demo")
    with pytest.raises(CompiledSpecError, match="pack demo"):
        fragment_set_hints(dataclasses.replace(demo, spec=str(tmp_path / "absent.json")))


def test_a_bad_spec_refuses_startup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    broken = _broken(tmp_path, {"v": 1, "sets": {"nosuch": {}}})
    fragments = [broken if f.pack == "demo" else f for f in features_desc.FRAGMENTS]
    monkeypatch.setattr(features_desc, "FRAGMENTS", fragments, raising=False)
    compiled_set_hints.cache_clear()
    try:
        with pytest.raises(CompiledSpecError, match="pack demo"):
            check_data_model([])
    finally:
        monkeypatch.undo()
        compiled_set_hints.cache_clear()
