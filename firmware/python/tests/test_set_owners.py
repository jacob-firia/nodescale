# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The set-owner index is current, and a bundle builds from it without shared/.

    uv run --no-project --with pytest==8.4.2 python -m pytest -q firmware/python/tests/test_set_owners.py

gen/nodescale_features/owners.json records which pack owns each committed set
(tools/set_owners.py writes it from shared/features_desc.py), so bundle.py
can check an application's imports without the data model. These tests fail
when the index is stale against the data model, and build the reference app
from a copy of firmware/python/ that has no shared/ beside it.
"""

import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PYDIR = os.path.dirname(HERE)
TOOLS = os.path.join(PYDIR, "tools")
#: The reference application's pack keeps its apps here.
DEMO_APPS = os.path.join(PYDIR, "..", "..", "packs", "demo", "apps")


def test_index_matches_the_data_model():
    r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "set_owners.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, (
        "gen/nodescale_features/owners.json is stale against shared/features_*.py. Regenerate the "
        "modules, then the index:\n"
        "  python3 shared/features_desc.py --generate-mpy --output-dir firmware/python/gen/nodescale_features\n"
        "  python3 firmware/python/tools/set_owners.py\n" + r.stderr)


def _detached_copy(tmp_path):
    """firmware/python/ alone, at <tmp>/firmware/python, with no shared/ above it, and the
    reference application in its apps/."""
    root = tmp_path / "firmware" / "python"
    for part in ("lib", "gen", "tools"):
        shutil.copytree(os.path.join(PYDIR, part), root / part,
                        ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(DEMO_APPS, root / "apps", ignore=shutil.ignore_patterns("__pycache__"))
    assert not (tmp_path / "shared").exists()
    return root


def _build(bundle_py, out, *extra):
    out.mkdir()
    return subprocess.run(
        [sys.executable, "-I", str(bundle_py), "build", *extra, "--source", "--out", str(out)],
        capture_output=True, text=True)


def test_reference_bundle_builds_without_shared(tmp_path):
    root = _detached_copy(tmp_path)
    alone = _build(root / "tools" / "bundle.py", tmp_path / "alone", "envsensor")
    assert alone.returncode == 0, alone.stderr
    beside = _build(os.path.join(TOOLS, "bundle.py"), tmp_path / "beside", "envsensor", "--apps", DEMO_APPS)
    assert beside.returncode == 0, beside.stderr
    (a,) = (tmp_path / "alone").glob("*.fpk")
    (b,) = (tmp_path / "beside").glob("*.fpk")
    assert a.read_bytes() == b.read_bytes()


def test_another_packs_set_is_refused_without_shared(tmp_path):
    root = _detached_copy(tmp_path)
    app = root / "apps" / "intruder"
    app.mkdir()
    (app / "app.json").write_text(json.dumps({"name": "intruder", "version": "0.1.0", "api": 11,
                                              "pack": "other"}))
    (app / "main.py").write_text("from nodescale_features import envsns\n")
    r = _build(root / "tools" / "bundle.py", tmp_path / "out", "intruder")
    assert r.returncode != 0
    assert "a set of the demo pack" in r.stderr


def test_an_uncommitted_set_without_shared_names_the_gap(tmp_path):
    root = _detached_copy(tmp_path)
    app = root / "apps" / "stranger"
    app.mkdir()
    (app / "app.json").write_text(json.dumps({"name": "stranger", "version": "0.1.0", "api": 11,
                                              "pack": "other"}))
    (app / "main.py").write_text("from nodescale_features import gearbox\n")
    r = _build(root / "tools" / "bundle.py", tmp_path / "out", "stranger")
    assert r.returncode != 0
    assert "no committed module, and no shared/" in r.stderr


def test_the_demo_packs_module_is_kept_in_its_pack():
    """The demo pack's generated module lives in the pack; the package links to it, and the
    generator writes through the link."""
    link = os.path.join(PYDIR, "gen", "nodescale_features", "envsns.py")
    kept = os.path.join(PYDIR, "..", "..", "packs", "demo", "gen", "nodescale_features", "envsns.py")
    assert os.path.islink(link)
    assert not os.path.islink(kept)
    assert os.path.realpath(link) == os.path.realpath(kept)
