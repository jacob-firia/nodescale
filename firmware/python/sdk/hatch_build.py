# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Carry the bundle tool and its formats from firmware/python/ into the SDK's packages.

The SDK builds bundles with the same files the tree does: tools/bundle.py, its codecs and
limits, the committed core set modules and the shared drivers. In the tree they sit beside
this project (``../tools``, ``../gen``, ``../lib``); in an sdist they sit inside it, at
``src/nodescale_sdk/_fw/``. So a wheel built from the tree and a wheel built from the sdist
hold the same ``nodescale_sdk/_fw/``, and a stranger can build the wheel from the sdist alone.
"""

from __future__ import annotations

import os

from hatchling.builders.constants import EXCLUDED_DIRECTORIES, EXCLUDED_FILES
from hatchling.builders.hooks.plugin.interface import BuildHookInterface

#: What the SDK carries, relative to firmware/python/, and where it lands under nodescale_sdk/_fw/.
CARRIED = (
    "tools/bundle.py",
    "tools/spec_v1.py",
    "tools/set_v1.py",
    "tools/bundle_limits.py",
    "tools/mpy_tables.py",
    "tools/_romfs.py",
    "gen/nodescale_features",
    "lib",
)


class CarryFirmwareFiles(BuildHookInterface):
    PLUGIN_NAME = "custom"

    def initialize(self, version: str, build_data: dict) -> None:
        tree = os.path.normpath(os.path.join(self.root, ".."))
        if not os.path.exists(os.path.join(tree, "tools", "bundle.py")):
            # An sdist: the files are already in src/nodescale_sdk/_fw/, packaged with the rest.
            return
        prefix = "src/nodescale_sdk/_fw/" if self.target_name == "sdist" else "nodescale_sdk/_fw/"
        for rel in CARRIED:
            for path in _files(os.path.join(tree, rel)):
                # os.path.realpath: tools/spec_v1.py and its kin are links into shared/spec/, and
                # gen/nodescale_features/envsns.py into the demo pack. An sdist keeps a link as a
                # link, so each file is carried as the file it names.
                dest = prefix + os.path.relpath(path, tree).replace(os.sep, "/")
                build_data["force_include"][os.path.realpath(path)] = dest


def _files(path: str) -> list[str]:
    """``path`` itself, or every file below the folder ``path`` that hatchling would walk."""
    if not os.path.isdir(path):
        return [path]
    found = []
    for root, dirs, files in os.walk(path):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRECTORIES)
        found += [os.path.join(root, f) for f in sorted(files) if f not in EXCLUDED_FILES]
    return found
