# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The asset tag types: the packs declare them, the core lists and parses exactly those."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, TypeAdapter

from src.core.asset_tags.constants import AssetTagType
from src.core.asset_tags.tag_types import TAG_TYPES, TagTypeAction, TagTypes
from src.core.asset_tags.use_cases.queries.get_asset_tag_types import get_asset_tag_types

pytestmark = pytest.mark.unit


class _Tagged(BaseModel):
    type: AssetTagType


@pytest.fixture
def no_tag_types() -> None:
    """A product whose packs declare no types."""
    TAG_TYPES.reset()
    AssetTagType.reset()


class TestTagTypes:
    def test_install_keeps_the_declaration_order(self) -> None:
        types = TagTypes()
        types.install([("b", TagTypeAction()), ("a", TagTypeAction(preset=1))])

        assert list(types.all()) == ["b", "a"]
        assert types.action("a") == TagTypeAction(preset=1)
        assert types.action("c") is None

    def test_a_type_declared_twice_is_refused_and_the_installed_types_stay(self) -> None:
        types = TagTypes()
        types.install([("a", TagTypeAction())])

        with pytest.raises(ValueError, match=r"\['b'\]"):
            types.install([("b", TagTypeAction()), ("b", TagTypeAction(preset=1))])

        assert list(types.all()) == ["a"]

    def test_reset_forgets_every_type(self) -> None:
        types = TagTypes()
        types.install([("a", TagTypeAction())])
        types.reset()

        assert dict(types.all()) == {}


@pytest.mark.usefixtures("no_tag_types")
class TestNoDeclaredTypes:
    def test_the_catalog_is_empty(self) -> None:
        assert get_asset_tag_types().types == []

    def test_no_value_parses(self) -> None:
        with pytest.raises(ValueError, match="survey"):
            AssetTagType("survey")
        with pytest.raises(ValueError, match="is not a valid AssetTagType"):
            _Tagged(type="survey")  # type: ignore[arg-type]

    def test_the_schema_lists_no_values(self) -> None:
        schema = TypeAdapter(AssetTagType).json_schema()

        assert "enum" not in schema
        assert schema["type"] == "string"
        assert schema["title"] == "AssetTagType"


@pytest.mark.usefixtures("declared_tag_types")
class TestDeclaredTypes:
    def test_the_catalog_lists_each_declared_type_in_order(self) -> None:
        types = get_asset_tag_types().types

        assert [t.id for t in types] == ["survey", "locate"]
        survey, locate = types
        assert (survey.display_name, survey.preset, survey.lights_lamp) == ("Survey", 2, False)
        assert (locate.display_name, locate.preset, locate.lights_lamp) == ("Locate", None, True)

    def test_a_type_with_no_display_name_shows_its_value(self) -> None:
        TAG_TYPES.install([("plain", TagTypeAction())])
        AssetTagType.register(["plain"])

        assert [t.display_name for t in get_asset_tag_types().types] == ["plain"]

    def test_a_declared_value_parses_and_serializes_as_its_string(self) -> None:
        tagged = _Tagged(type="survey")  # type: ignore[arg-type]

        assert tagged.type is AssetTagType("survey")
        assert tagged.type == "survey"
        assert tagged.model_dump(mode="json") == {"type": "survey"}

    def test_an_undeclared_value_is_refused(self) -> None:
        with pytest.raises(ValueError, match="is not a valid AssetTagType"):
            _Tagged(type="undeclared")  # type: ignore[arg-type]
