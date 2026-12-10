# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mesh test CLI (``gateway-cli``) imports in a fresh interpreter and names its entry point."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

GATEWAY_SERVER = Path(__file__).resolve().parents[3]

pytestmark = pytest.mark.unit


def test_the_cli_imports_on_its_own() -> None:
    # A fresh interpreter: an import cycle between the mesh slice and the core's
    # sync managers shows only when nothing else imported either first.
    result = subprocess.run(
        [sys.executable, "-c", "import src.cli.mesh.gateway_client as m; assert callable(m.run)"],
        cwd=GATEWAY_SERVER,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_entry_point_is_the_cli() -> None:
    scripts = tomllib.loads((GATEWAY_SERVER / "pyproject.toml").read_text())["project"]["scripts"]
    assert scripts["gateway-cli"] == "src.cli.mesh.gateway_client:run"
