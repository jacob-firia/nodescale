# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fixtures for the asset tag tests: a product's declared tag types."""

from __future__ import annotations

import pytest

from src.core.asset_tags.constants import AssetTagType
from src.core.asset_tags.tag_types import TAG_TYPES, TagTypeAction

#: Two types a product might declare: one that holds a device at a preset, one that lights a lamp.
DECLARED_TAG_TYPES = {
    "survey": TagTypeAction(display_name="Survey", description="Hold at preset 2", preset=2),
    "locate": TagTypeAction(display_name="Locate", description="Light the nearest lamp", lights_lamp=True),
}


@pytest.fixture
def declared_tag_types() -> dict[str, TagTypeAction]:
    """Declare :data:`DECLARED_TAG_TYPES`, as composing a product whose packs declare them does.

    The process-global reset before each test puts back the default product's types.
    """
    TAG_TYPES.install(DECLARED_TAG_TYPES.items())
    AssetTagType.reset()
    AssetTagType.register(DECLARED_TAG_TYPES)
    return DECLARED_TAG_TYPES
