# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for decommission_asset_tag."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.asset_tags.use_cases.commands.decommission_asset_tag import decommission_asset_tag

pytestmark = pytest.mark.unit

MAC = "00:11:22:33:44:55"


def test_decommission_calls_repo_delete() -> None:
    repo = MagicMock()

    decommission_asset_tag(mac=MAC, repo=repo)

    repo.delete.assert_called_once_with(MAC)


def test_decommission_propagates_lookup_error() -> None:
    repo = MagicMock()
    repo.delete.side_effect = LookupError("not found")

    with pytest.raises(LookupError):
        decommission_asset_tag(mac=MAC, repo=repo)
