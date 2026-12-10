# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""An application's set declaration (shared/spec/set_v1.py) encodes as the compiled encoder does.

    uv run --no-project --with pytest==8.4.2 python -m pytest -q firmware/python/tests/test_set_declarations.py

A set the application declares in sets/<name>.json reaches the node as a schema blob that
set_v1 writes; a set compiled in reaches it as one shared/feature_encoder.py writes. The node
parses both with one parser, so the two writers must agree byte for byte. Every committed
module in gen/nodescale_features/ is declared here from the data model and re-encoded with
set_v1: its blob must be the module's SCHEMA.
"""

import ast
import json
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PYDIR = os.path.dirname(HERE)
GEN = os.path.join(PYDIR, "gen", "nodescale_features")
SHARED = os.path.normpath(os.path.join(PYDIR, "..", "..", "shared"))
sys.path.insert(0, os.path.join(PYDIR, "tools"))
sys.path.insert(0, SHARED)

import features_desc  # noqa: E402
from feature_encoder import _resolve_array_count  # noqa: E402
import set_v1  # noqa: E402

REGISTRY = features_desc.get_registry()
ACCESS = {v: k for k, v in set_v1.ACCESS.items()}
CHANGES = {v: k for k, v in set_v1.CHANGES.items()}
TYPES = {v: k for k, v in set_v1.TYPES.items()}


def _module_schema(name):
    tree = ast.parse(open(os.path.join(GEN, name + ".py")).read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "SCHEMA" for t in node.targets):
            return node.value.value
    raise AssertionError("%s.py has no SCHEMA" % name)


def _declaration(fs):
    """The set *fs* of the data model, written as an application would declare it."""
    by_field = {p.c_field_name: p.name for p in fs.properties}
    props = {}
    for p in fs.properties:
        d = {"name": p.name, "type": TYPES[int(p.prop_type)], "access": ACCESS[int(p.access)]}
        if int(p.change_detect):
            d["change"] = CHANGES[int(p.change_detect)]
        if d["type"] in ("float_array", "uint8_array", "uint64_array", "byte_string", "text"):
            d["count"] = _resolve_array_count(p.array_max_count, fs.constants, REGISTRY.global_constants)
            if p.count_field:
                d["count_prop"] = by_field[p.count_field]
        init = REGISTRY._resolve_init(p, fs)
        d["init"] = "nan" if isinstance(init, float) and math.isnan(init) else init
        props[str(p.key)] = d
    return {"key": fs.key, "props": props}


COMMITTED = sorted(n[:-3] for n in os.listdir(GEN) if n.endswith(".py") and n != "__init__.py")


@pytest.mark.parametrize("name", COMMITTED)
def test_a_declared_set_encodes_as_its_committed_module(name):
    expected = _module_schema(name)
    if expected is None:
        pytest.skip("%s is compiled in only (SCHEMA = None)" % name)
    fs = REGISTRY.features[name]
    decl = set_v1.check(name, _declaration(fs), app=False)
    position = REGISTRY.positions.get(name, set_v1.NO_POSITION)
    assert set_v1.schema_blob(name, decl, position) == expected


CLIMATE = {
    "key": 80,
    "description": "Readings from the climate board",
    "props": {
        "1": {"name": "air_temp", "type": "float", "access": "read", "change": "deadband_1_0",
              "description": "Air temperature (C)"},
        "4": {"name": "sample_interval", "type": "uint16", "access": "rw_nv", "init": 10},
        "5": {"name": "n_samples", "type": "uint8", "access": "read"},
        "6": {"name": "samples", "type": "float_array", "access": "read_vol", "count": 8,
              "count_prop": "n_samples"},
    },
    "constants": {"MAX_SAMPLES": 8},
}


def test_the_module_carries_the_blob_and_the_names():
    src = set_v1.module_source("climate", CLIMATE, "sets/climate.json")
    tree = ast.parse(src)
    names = {t.id: node.value for node in tree.body if isinstance(node, ast.Assign) for t in node.targets}
    assert names["SCHEMA"].value == set_v1.schema_blob("climate", CLIMATE)
    assert names["NAME"].value == "climate"
    consts = {n: v.args[0].value for n, v in names.items() if isinstance(v, ast.Call)}
    assert consts == {"KEY": 80, "AIR_TEMP": 1, "SAMPLE_INTERVAL": 4, "N_SAMPLES": 5, "SAMPLES": 6,
                      "MAX_SAMPLES": 8}


def test_the_blob_names_the_array_count_by_its_index():
    blob = set_v1.schema_blob("climate", CLIMATE)
    assert blob[:5] == bytes([1, 80, set_v1.NO_POSITION, 4, 7])
    samples = blob.index(b"\x07samples") - 7          # its fixed fields: <BBBBHB
    assert blob[samples:samples + 8] == bytes([6, 8, 0x09, 0, 8, 0, 2, 7])


def test_from_json_reads_a_file():
    assert set_v1.from_json("climate", json.dumps(CLIMATE))["key"] == 80


def _with(path, value):
    decl = json.loads(json.dumps(CLIMATE))
    at = decl
    for part in path[:-1]:
        at = at[part]
    if value is None:
        del at[path[-1]]
    else:
        at[path[-1]] = value
    return decl


@pytest.mark.parametrize("decl, says", [
    (_with(["key"], 13), "key from 32 to 239"),
    (_with(["key"], 240), "key from 32 to 239"),
    (_with(["props", "1", "type"], "double"), "is not one of"),
    (_with(["props", "1", "access"], "rw_vol"), "is not one of"),
    (_with(["props", "1", "name"], "Air"), "a letter"),
    (_with(["props", "4", "name"], "air_temp"), "is also property 1"),
    (_with(["props", "6", "count"], None), "count"),
    (_with(["props", "1", "count"], 2), "has no count"),
    (_with(["props", "6", "count_prop"], "air_temp"), "no unsigned integer property"),
    (_with(["props", "4", "init"], 1.5), "not a whole number"),
    (_with(["props", "0"], {"name": "x", "type": "bool", "access": "read"}), "1 to 255"),
    (_with(["props", "1", "unit"], "C"), "unknown field unit"),
    (_with(["constants"], {"AIR_TEMP": 3}), "also property 1"),
    (_with(["props"], {}), "1 to 64 properties"),
])
def test_a_declaration_the_node_would_refuse_is_refused(decl, says):
    with pytest.raises(set_v1.DeclarationError, match=says):
        set_v1.check("climate", decl)


def test_a_set_name_the_node_cannot_carry_is_refused():
    with pytest.raises(set_v1.DeclarationError, match="1 to 15"):
        set_v1.check("climate_board_readings", CLIMATE)


def test_set_v1_numbers_types_access_and_change_as_the_encoder_does():
    """set_v1's tables are the format's; the encoder's enums (and the SDK's fakes, which read
    set_v1) hold the same numbers."""
    from feature_encoder import ChangeDetect, PropAccess, PropType

    assert set_v1.TYPES == {t.name.lower(): int(t) for t in PropType}
    assert set_v1.CHANGES == {c.name.lower(): int(c) for c in ChangeDetect}
    assert set_v1.ACCESS == {name: int(PropAccess[name.upper()]) for name in set_v1.ACCESS}
