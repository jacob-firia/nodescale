# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's descriptions of the core's schemas reach the served API document, and only its text."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import BaseModel, Field

from src.api.openapi_descriptions import apply_schema_descriptions
from src.core.shared.schemas.schema_descriptions import SCHEMA_DESCRIPTIONS, SchemaDescriptions

pytestmark = pytest.mark.unit


class Reading(BaseModel):
    """A reading, in the core's words."""

    level: float | None = Field(None, description="The level")
    unit: str = "m"


def _app() -> FastAPI:
    app = FastAPI()

    @app.get("/reading", response_model=Reading)
    def reading() -> Reading:
        return Reading()

    apply_schema_descriptions(app)
    return app


def _schema(app: FastAPI) -> dict[str, Any]:
    return app.openapi()["components"]["schemas"]["Reading"]


@pytest.fixture(autouse=True)
def _restore() -> Any:
    yield
    SCHEMA_DESCRIPTIONS.reset()


def test_with_no_descriptions_the_document_is_the_cores() -> None:
    plain = FastAPI()

    @plain.get("/reading", response_model=Reading)
    def reading() -> Reading:
        return Reading()

    assert _app().openapi() == plain.openapi()


def test_a_pack_words_a_schema_and_its_properties() -> None:
    SCHEMA_DESCRIPTIONS.install(
        [("Reading", "A tide reading."), ("Reading.level", "Water level (m)"), ("Reading.unit", "Always m")]
    )
    schema = _schema(_app())

    assert schema["description"] == "A tide reading."
    assert schema["properties"]["level"]["description"] == "Water level (m)"
    # A property the core leaves undescribed gains the pack's words.
    assert schema["properties"]["unit"]["description"] == "Always m"
    # Nothing but text changes.
    assert set(schema["properties"]) == {"level", "unit"}
    assert schema["properties"]["level"]["anyOf"] == [{"type": "number"}, {"type": "null"}]


def test_a_key_naming_nothing_in_the_document_is_refused_and_never_kept() -> None:
    SCHEMA_DESCRIPTIONS.install([("Reading.depth", "No such property"), ("Gone", "No such schema")])
    app = _app()

    with pytest.raises(ValueError, match=r"\['Gone', 'Reading.depth'\]"):
        app.openapi()
    # The unworded document is not served on the next request either.
    assert app.openapi_schema is None
    with pytest.raises(ValueError, match="Reading.depth"):
        app.openapi()


def test_two_packs_wording_one_key_or_a_malformed_key_are_refused() -> None:
    descriptions = SchemaDescriptions()
    descriptions.install([("Reading.level", "One")])
    with pytest.raises(ValueError, match=r"\['Reading.level'\]"):
        descriptions.install([("Reading.level", "One"), ("Reading.level", "Other")])
    with pytest.raises(ValueError, match="names no schema"):
        descriptions.install([(".level", "No schema")])
    with pytest.raises(ValueError, match="names no schema"):
        descriptions.install([("Reading.", "No property")])
    assert dict(descriptions.items()) == {"Reading.level": "One"}
