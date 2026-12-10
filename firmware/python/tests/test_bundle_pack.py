# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""bundle.py namespaces an application's data by its own name unless app.json names a pack.

    uv run --no-project --with pytest==8.4.2 python -m pytest -q firmware/python/tests/test_bundle_pack.py

The node keeps a pack's NV apart and drops another pack's sets, and the gateway
reads a node's keys in its pack, so a pack per application isolates its data.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PYDIR = os.path.dirname(HERE)
TOOLS = os.path.join(PYDIR, "tools")
sys.path.insert(0, TOOLS)

import bundle  # noqa: E402

_ABSENT = object()


def _header(tmp_path, pack=_ABSENT):
    """The header of a bundle of app ``hello`` (no feature sets), its app.json's pack as given."""
    app = tmp_path / "apps" / "hello"
    app.mkdir(parents=True)
    meta = {"name": "hello", "version": "0.1.0", "api": 11}
    if pack is not _ABSENT:
        meta["pack"] = pack
    (app / "app.json").write_text(json.dumps(meta))
    (app / "main.py").write_text("print('hello')\n")
    out = tmp_path / "out"
    out.mkdir()
    r = subprocess.run(
        [sys.executable, "-I", os.path.join(TOOLS, "bundle.py"), "build", "hello", "--source",
         "--apps", str(tmp_path / "apps"), "--out", str(out)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    (fpk,) = out.glob("*.fpk")
    header, _ = bundle.read(fpk.read_bytes())
    return header


def test_with_no_pack_an_app_is_its_own_pack(tmp_path):
    assert _header(tmp_path)["pack"] == "hello"


def test_a_named_pack_is_kept(tmp_path):
    assert _header(tmp_path, "climate")["pack"] == "climate"


def test_a_null_pack_builds_a_bundle_with_none(tmp_path):
    assert "pack" not in _header(tmp_path, None)
