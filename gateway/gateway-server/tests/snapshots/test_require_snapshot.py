# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A missing committed snapshot fails its test; it is never written and skipped."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.snapshots._helpers import require_snapshot

if TYPE_CHECKING:
    from pathlib import Path


def test_a_missing_snapshot_fails(tmp_path: Path) -> None:
    missing = tmp_path / "demo.openapi.json"

    with pytest.raises(pytest.fail.Exception, match="demo.openapi.json is missing"):
        require_snapshot(missing)

    assert not missing.exists(), "the check must not write the snapshot it found missing"


def test_a_present_snapshot_passes(tmp_path: Path) -> None:
    present = tmp_path / "demo.openapi.json"
    present.write_text("{}\n", encoding="utf-8")

    require_snapshot(present)
