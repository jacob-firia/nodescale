# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The SDK's _abi.py is what the core's sources give (tools/gen_sdk_abi.py).

    uv run --no-project --with pytest==8.4.2 python -m pytest -q firmware/python/tests/test_sdk_abi.py

The published SDK carries the core's API version, the .mpy format and the native architecture
as a generated copy. A core that moves to API 12, or a MicroPython update that changes the
.mpy sub-version, must regenerate it, or `nodescale app check` would tell developers the wrong
floor.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))

import gen_sdk_abi  # noqa: E402


def test_the_committed_abi_is_current():
    assert gen_sdk_abi.main(["--check"]) == 0


def test_a_stale_abi_fails(tmp_path, monkeypatch, capsys):
    stale = tmp_path / "_abi.py"
    stale.write_text(gen_sdk_abi.render().replace("API_VERSION = ", "API_VERSION = 1"))
    monkeypatch.setattr(gen_sdk_abi, "OUT", str(stale))
    assert gen_sdk_abi.main(["--check"]) == 1
    assert "is stale; run firmware/python/tools/gen_sdk_abi.py" in capsys.readouterr().err


def test_the_values_come_from_the_core(monkeypatch, tmp_path):
    header = tmp_path / "modnodescale.h"
    header.write_text("// a core a version on\n#define NODESCALE_API_VERSION 12\n")
    monkeypatch.setattr(gen_sdk_abi, "MODNODESCALE", str(header))
    assert "API_VERSION = 12\n" in gen_sdk_abi.render()


def test_the_sdk_exports_them():
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "sdk", "src"))
    import nodescale_sdk
    from nodescale_sdk import _abi

    assert (nodescale_sdk.API_VERSION, nodescale_sdk.MPY_VERSION, nodescale_sdk.MPY_ARCH) == (
        _abi.API_VERSION, _abi.MPY_VERSION, _abi.MPY_ARCH)
