# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""bundle.py builds the sets an application declares in sets/<name>.json.

    uv run --no-project --with pytest==8.4.2 python -m pytest -q firmware/python/tests/test_bundle_declared_sets.py

A declared set becomes lib/nodescale_features/<name>.py, whose SCHEMA the node registers and the
gateway learns at upload; the declaration stays out of the bundle. The build needs nothing
from shared/, and refuses a set that would collide with another's name or key.
"""

import ast
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PYDIR = os.path.dirname(HERE)
TOOLS = os.path.join(PYDIR, "tools")
sys.path.insert(0, TOOLS)

import bundle  # noqa: E402
import set_v1  # noqa: E402

CLIMATE = {
    "key": 80,
    "description": "Readings from the climate board",
    "props": {
        "1": {"name": "air_temp", "type": "float", "access": "read", "change": "deadband_1_0"},
        "4": {"name": "sample_interval", "type": "uint16", "access": "rw_nv", "init": 10},
    },
}
SPEC = {"v": 1, "sets": {"climate": {"label": "Climate", "props": {
    "1": {"label": "Air temperature", "unit": "°C", "decimals": 1},
    "4": {"label": "Sample interval", "unit": "s", "writable": True}}}}}


def _app(root, sets, meta=None, spec=None, main="from nodescale_features import climate\n"):
    app = root / "apps" / "hello"
    (app / "sets").mkdir(parents=True)
    (app / "app.json").write_text(json.dumps(meta or {"name": "hello", "version": "0.1.0", "api": 11}))
    (app / "main.py").write_text(main)
    for name, decl in sets.items():
        body = decl if isinstance(decl, str) else json.dumps(decl)
        (app / "sets" / name).write_text(body)
    if spec is not None:
        (app / "spec.json").write_text(json.dumps(spec))
    return root / "apps"


def _build(apps, tools=TOOLS, out=None):
    out = out or apps.parent / "out"
    out.mkdir(exist_ok=True)
    return subprocess.run(
        [sys.executable, "-I", os.path.join(tools, "bundle.py"), "build", "hello", "--source",
         "--apps", str(apps), "--out", str(out)], capture_output=True, text=True), out


def _files(out):
    (fpk,) = out.glob("*.fpk")
    return bundle.read(fpk.read_bytes())[1]


def _schema(body):
    for node in ast.parse(body).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "SCHEMA" for t in node.targets):
            return node.value.value
    raise AssertionError("no SCHEMA")


def test_a_declared_set_is_carried_as_its_module(tmp_path):
    r, out = _build(_app(tmp_path, {"climate.json": CLIMATE}, spec=SPEC))
    assert r.returncode == 0, r.stderr
    files = _files(out)
    assert _schema(files["lib/nodescale_features/climate.py"]) == set_v1.schema_blob("climate", CLIMATE)
    assert "lib/nodescale_features/__init__.py" in files
    assert not any(p.startswith("sets/") for p in files)
    assert "spec.cbor" in files


def test_a_declared_set_the_code_does_not_import_is_still_carried(tmp_path):
    r, out = _build(_app(tmp_path, {"climate.json": CLIMATE}, main="print('hello')\n"))
    assert r.returncode == 0, r.stderr
    assert "lib/nodescale_features/climate.py" in _files(out)


def test_it_builds_with_no_shared_beside_it(tmp_path):
    root = tmp_path / "firmware" / "python"
    for part in ("lib", "gen", "tools"):
        shutil.copytree(os.path.join(PYDIR, part), root / part, ignore=shutil.ignore_patterns("__pycache__"))
    apps = _app(tmp_path / "work", {"climate.json": CLIMATE}, spec=SPEC)
    r, out = _build(apps, tools=str(root / "tools"))
    assert r.returncode == 0, r.stderr
    assert "lib/nodescale_features/climate.py" in _files(out)


def test_the_spec_is_checked_against_the_declared_set(tmp_path):
    spec = json.loads(json.dumps(SPEC))
    spec["sets"]["climate"]["props"]["1"]["writable"] = True
    r, _ = _build(_app(tmp_path, {"climate.json": CLIMATE}, spec=spec))
    assert r.returncode != 0
    assert "spec.json" in r.stderr


def test_a_bad_declaration_names_its_file(tmp_path):
    r, _ = _build(_app(tmp_path, {"climate.json": dict(CLIMATE, key=9)}))
    assert r.returncode != 0
    assert "sets/climate.json" in r.stderr and "key from 32 to 239" in r.stderr


def test_a_declaration_that_is_not_json_is_refused(tmp_path):
    r, _ = _build(_app(tmp_path, {"climate.json": "{key: 80"}))
    assert r.returncode != 0 and "not JSON" in r.stderr


def test_only_declarations_go_in_sets(tmp_path):
    r, _ = _build(_app(tmp_path, {"climate.json": CLIMATE, "notes.txt": "x"}))
    assert r.returncode != 0 and "only <name>.json" in r.stderr


def test_a_committed_sets_name_is_refused(tmp_path):
    r, _ = _build(_app(tmp_path, {"envsns.json": CLIMATE}, main="print('hello')\n"))
    assert r.returncode != 0 and "a set of the demo pack" in r.stderr


def test_a_key_of_the_apps_named_packs_set_is_refused(tmp_path):
    meta = {"name": "hello", "version": "0.1.0", "api": 11, "pack": "demo"}
    r, _ = _build(_app(tmp_path, {"climate.json": dict(CLIMATE, key=64)}, meta=meta))
    assert r.returncode != 0 and "the demo pack's set envsns" in r.stderr


def test_two_declarations_cannot_share_a_key(tmp_path):
    other = dict(CLIMATE, props={"1": {"name": "lux", "type": "float", "access": "read"}})
    r, _ = _build(_app(tmp_path, {"climate.json": CLIMATE, "light.json": other}))
    assert r.returncode != 0 and "also sets/" in r.stderr
