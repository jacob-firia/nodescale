# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Which built web app the gateway serves."""

from __future__ import annotations

from pathlib import Path

import src.app
from src.app import web_build_dir


def test_unset_serves_web_build_beside_src() -> None:
    assert web_build_dir("") == (Path(src.app.__file__).parent.parent / "web-build").resolve()


def test_a_named_folder_is_served(tmp_path: Path) -> None:
    assert web_build_dir(str(tmp_path / "web-build")) == (tmp_path / "web-build").resolve()
