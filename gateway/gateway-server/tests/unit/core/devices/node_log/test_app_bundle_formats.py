# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every application in the framework: the gateway's scan of its bundle finds every log format.

A node's ``nodescale.sys.log`` records name their format by its hash, and the
gateway learns an application's formats only from its bundle, at upload
(``strings_in_bundle``). So each format an application logs must be a string
literal the scan finds, in a source bundle and in a bytecode one. Each
application of the framework's packs (``packs/<pack>/apps/``) is built with its own
``bundle.py``; the formats are its ``log_calls()``, the calls the build warns
about when a format is not a literal. A product holds its packs' applications
to the same rule in its own tests.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from src.core.devices.node_log.dictionary import strings_in_bundle

if TYPE_CHECKING:
    from types import ModuleType

pytestmark = pytest.mark.unit

# node_log -> devices -> core -> unit -> tests -> gateway-server -> gateway -> the framework's root
FRAMEWORK = Path(__file__).resolve().parents[7]
TOOLS = FRAMEWORK / "firmware" / "python" / "tools"
#: Each application of the framework's packs, by name: the folder its pack keeps its apps in.
APPS = {p.parent.name: p.parent.parent for p in FRAMEWORK.glob("packs/*/apps/*/app.json")}
APP_NAMES = sorted(APPS)


def _bundle_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("bundle_tool", TOOLS / "bundle.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUNDLE = _bundle_tool()


def _formats(app: str) -> tuple[set[str], list[str]]:
    """The application's literal formats, and where a format is not a literal."""
    _, files = BUNDLE.collect(app, {}, str(APPS[app]))
    literal: set[str] = set()
    other: list[str] = []
    for path, src in files:
        if not path.endswith(".py") or isinstance(src, bytes):
            continue
        for line, fmt in BUNDLE.log_calls(Path(src).read_text(), src):
            if fmt is None:
                other.append(f"{os.path.relpath(src, FRAMEWORK)}:{line}")
            else:
                literal.add(fmt)
    return literal, other


def test_the_framework_has_applications() -> None:
    assert "envsensor" in APP_NAMES


@pytest.mark.parametrize("app", APP_NAMES)
def test_every_format_is_a_literal(app: str) -> None:
    _, other = _formats(app)
    assert other == [], f"nodescale.sys.log with a format that is not a literal: {other}"


@pytest.mark.parametrize("app", APP_NAMES)
@pytest.mark.parametrize("source", [True, False], ids=["source", "bytecode"])
def test_the_gateway_finds_every_format_in_the_bundle(app: str, source: bool, tmp_path: Path) -> None:
    if not source and not os.path.exists(BUNDLE.MPY_CROSS):
        pytest.skip("mpy-cross is not built (make -C firmware/micropython/mpy-cross)")
    formats, _ = _formats(app)
    # Only read here: a source bundle can be too big for a node's slot beside
    # its rollback copy, which the build refuses for a node (bundle.py).
    _, _, blob = BUNDLE.build(app, source=source, out_dir=str(tmp_path), apps=str(APPS[app]), check_slot=False)
    found = {f.fmt for f in strings_in_bundle(blob, f"{app}.fpk")}
    assert formats <= found, f"not found by the gateway's scan: {sorted(formats - found)}"


def test_log_calls_tells_a_literal_from_the_rest() -> None:
    src = (
        "from nodescale import sys\n"
        "import nodescale\n"
        "sys.log(sys.WARNING, 'a: %d', 1)\n"
        "nodescale.sys.log(sys.ERROR, 'b')\n"
        "sys.log(sys.WARNING, f'c: {x}')\n"
        "sys.log(sys.WARNING, 'd: %d' % 2)\n"
        "logger.log(1, 'not ours')\n"
        "sys.log(sys.WARNING)\n"
    )
    assert BUNDLE.log_calls(src) == [(3, "a: %d"), (4, "b"), (5, None), (6, None)]
