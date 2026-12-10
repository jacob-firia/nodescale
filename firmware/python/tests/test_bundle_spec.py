# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""bundle.py compiles an application's spec.json into spec.cbor, checked against its sets.

    uv run --no-project --with pytest==8.4.2 python -m pytest -q firmware/python/tests/test_bundle_spec.py

The format is shared/spec/spec_v1.py, which bundle.py reads through its link
tools/spec_v1.py. The reference application's spec.json is the format's golden
vector, so its bundle carries exactly the vector's bytes.
"""

import json
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PYDIR = os.path.dirname(HERE)
#: The reference application's pack keeps its apps here.
DEMO_APPS = os.path.join(PYDIR, "..", "..", "packs", "demo", "apps")
TOOLS = os.path.join(PYDIR, "tools")
VECTORS = os.path.normpath(os.path.join(PYDIR, "..", "..", "shared", "spec", "vectors"))
GEN = os.path.join(PYDIR, "gen", "nodescale_features")
sys.path.insert(0, TOOLS)

import bundle  # noqa: E402


def _build(apps, out, app="envsensor"):
    out.mkdir()
    return subprocess.run(
        [sys.executable, "-I", os.path.join(TOOLS, "bundle.py"), "build", app, "--source",
         "--apps", str(apps), "--out", str(out)], capture_output=True, text=True)


def _app_copy(tmp_path, spec=None, name="spec.json"):
    apps = tmp_path / "apps"
    shutil.copytree(os.path.join(DEMO_APPS, "envsensor"), apps / "envsensor",
                    ignore=shutil.ignore_patterns("__pycache__"))
    if spec is not None:
        (apps / "envsensor" / name).write_bytes(spec if isinstance(spec, bytes) else json.dumps(spec).encode())
    return apps


def _vector():
    with open(os.path.join(VECTORS, "envsns.spec.json")) as f:
        return json.load(f)


def test_the_reference_spec_is_the_golden_vector():
    with open(os.path.join(DEMO_APPS, "envsensor", "spec.json")) as f:
        assert json.load(f) == _vector()


def test_the_reference_bundle_carries_the_vectors_bytes(tmp_path):
    r = _build(DEMO_APPS, tmp_path / "out")
    assert r.returncode == 0, r.stderr
    (fpk,) = (tmp_path / "out").glob("*.fpk")
    _, files = bundle.read(fpk.read_bytes())
    assert "spec.json" not in files
    with open(os.path.join(VECTORS, "envsns.spec.cbor"), "rb") as f:
        assert files["spec.cbor"] == f.read()


def test_schema_facts_match_the_data_model():
    """The reader bundle.py uses on a module's SCHEMA agrees with the data model for every set."""
    fd = bundle._model()
    for fs in fd.get_registry().features.values():
        path = os.path.join(GEN, fs.name + ".py")
        if not os.path.exists(path):
            continue
        with open(path, "rb") as f:
            facts = bundle._set_facts(fs.name, f.read())
        assert facts == {p.key: bool(p.access & 2) for p in fs.properties}, fs.name


@pytest.mark.parametrize(("change", "error"), [
    (lambda d: d["sets"]["envsns"]["props"]["1"].update(writable=True), "the set's schema says read-only"),
    (lambda d: d["sets"].update(other={"label": "x"}), "the bundle carries no such set"),
    (lambda d: d["sets"]["envsns"]["props"].update({"99": {"label": "x"}}), "no property key 99"),
    (lambda d: d.update(v=2), "not version 1"),
])
def test_a_bad_spec_fails_the_build(tmp_path, change, error):
    doc = _vector()
    change(doc)
    apps = _app_copy(tmp_path, doc)
    r = _build(apps, tmp_path / "out")
    assert r.returncode != 0
    assert "spec.json: " in r.stderr and error in r.stderr


def test_spec_json_and_spec_cbor_together_are_refused(tmp_path):
    apps = _app_copy(tmp_path, b"\xa1av\x01", name="spec.cbor")
    r = _build(apps, tmp_path / "out")
    assert r.returncode != 0
    assert "not both" in r.stderr


def test_a_shipped_spec_cbor_is_checked(tmp_path):
    apps = _app_copy(tmp_path)
    os.remove(apps / "envsensor" / "spec.json")
    (apps / "envsensor" / "spec.cbor").write_bytes(b"\xa1av\x02")
    r = _build(apps, tmp_path / "out")
    assert r.returncode != 0
    assert "spec.cbor: " in r.stderr and "not version 1" in r.stderr
