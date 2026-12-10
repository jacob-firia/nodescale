# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The import path the core gives an application, per build profile (_paths.py).

    uv run --no-project --with pytest==8.4.2 python -m pytest -q firmware/python/tests/test_boot_paths.py

_paths.py is frozen into the core and called by _boot.py; it is pure, so it runs here under
CPython. A dev build keeps the path it always had; a secure build imports only the installed
application's folders and the frozen modules, never /apps/dev, /lib or the current folder.
"""

import itertools
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
FIRMWARE = os.path.abspath(os.path.join(HERE, "..", ".."))
MODULES = os.path.join(FIRMWARE, "node", "mp", "modules")
sys.path.insert(0, MODULES)

import _paths  # noqa: E402

APPS = [None, "/apps/a", "/apps/b"]


def _before(app, dev):
    """The path _boot.py built before the profile existed: what a dev build must keep."""
    path = []
    if dev:
        path.append(dev)
    path.append("")
    if app:
        path.append(app + "/lib")
    path.extend(("/lib", ".frozen"))
    return path, app or dev or "/"


@pytest.mark.parametrize("app,present", itertools.product(APPS, [False, True]))
def test_a_dev_build_keeps_its_path(app, present):
    dev = _paths.dev_dir(False, present)
    assert dev == ("/apps/dev" if present else None)
    assert (_paths.import_path(False, app, dev), _paths.start_dir(app, dev)) == _before(app, dev)


@pytest.mark.parametrize("app,present", itertools.product(APPS, [False, True]))
def test_a_secure_build_imports_only_the_installed_application(app, present):
    dev = _paths.dev_dir(True, present)
    assert dev is None, "a secure build never runs /apps/dev"
    path = _paths.import_path(True, app, dev)
    assert path[-1] == ".frozen"
    assert path[:-1] == ([app, app + "/lib"] if app else [])
    for never in ("/apps/dev", "/lib", "", "."):
        assert never not in path
    assert _paths.start_dir(app, dev) == (app or "/")


def test_boot_takes_its_path_from_the_policy():
    with open(os.path.join(MODULES, "_boot.py")) as f:
        src = f.read()
    assert "sys.path.extend(_paths.import_path(_secure, _app, _dev))" in src
    assert "_paths.dev_dir(_secure, " in src
    assert "sys.path.append" not in src and '"/apps/dev"' not in src


def test_the_profile_module_is_frozen():
    with open(os.path.join(FIRMWARE, "node", "mp", "manifest.py")) as f:
        assert 'freeze("$(NODESCALE_PROFILE_DIR)", "_profile.py")' in f.read()
    with open(os.path.join(FIRMWARE, "cmake", "secure_profile.cmake")) as f:
        assert "MICROPY_MANIFEST_NODESCALE_PROFILE_DIR" in f.read()
