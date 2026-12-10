# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""DELETE /api/v1/asset-tags/{mac}/commission command module."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.core.asset_tags.ports import AssetTagRepoPort


def decommission_asset_tag(
    *,
    mac: str,
    repo: AssetTagRepoPort,
) -> None:
    """Remove a tag's commissioning record.

    Raises:
        LookupError: Propagated from the repository when the MAC has no
            commissioned row. The route layer maps this to a 404.
    """
    repo.delete(mac)
