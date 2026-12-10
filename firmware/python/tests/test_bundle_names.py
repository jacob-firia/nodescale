# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The bundle build refuses an app name or version longer than the node keeps, which the node
would otherwise refuse only once the gateway sent the goal.

    uv run --no-project --with pytest==8.4.2 python -m pytest -q firmware/python/tests/test_bundle_names.py
"""

import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))

import bundle  # noqa: E402
import bundle_limits as limits  # noqa: E402


def make_app(tmp_path, name="small", version="1.0.0"):
    d = tmp_path / "apps" / name
    d.mkdir(parents=True)
    (d / "app.json").write_text(json.dumps({"name": name, "version": version, "api": 1}))
    (d / "main.py").write_text("x = 1\n")
    return str(tmp_path / "apps")


def test_a_version_at_the_limit_builds(tmp_path):
    v = "v" * limits.VERSION_MAX
    bundle.build("small", source=True, version=v, out_dir=str(tmp_path), apps=make_app(tmp_path))


def test_a_longer_version_is_refused(tmp_path):
    v = "v" * (limits.VERSION_MAX + 1)
    with pytest.raises(SystemExit, match="version .* is 16 characters; a node takes 1 to 15"):
        bundle.build("small", source=True, version=v, out_dir=str(tmp_path), apps=make_app(tmp_path))


def test_a_longer_version_in_app_json_is_refused(tmp_path):
    v = "0.2.0-c3db9c0f5b"
    with pytest.raises(SystemExit, match="version"):
        bundle.build("small", source=True, out_dir=str(tmp_path), apps=make_app(tmp_path, version=v))


def test_an_app_name_at_the_limit_builds(tmp_path):
    n = "a" * limits.APP_NAME_MAX
    bundle.build(n, source=True, out_dir=str(tmp_path), apps=make_app(tmp_path, name=n))


def test_a_longer_app_name_is_refused(tmp_path):
    n = "a" * (limits.APP_NAME_MAX + 1)
    with pytest.raises(SystemExit, match="app name .* is 24 characters; a node takes 1 to 23"):
        bundle.build(n, source=True, out_dir=str(tmp_path), apps=make_app(tmp_path, name=n))
