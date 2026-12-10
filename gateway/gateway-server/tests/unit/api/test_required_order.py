# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The description lists each schema's required properties sorted, wherever they are declared."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from src.api.required_order import install, sort_required

pytestmark = pytest.mark.unit


def test_a_schemas_required_list_is_sorted_and_flags_are_left_alone() -> None:
    document: dict[str, Any] = {
        "paths": {
            "/x": {
                "get": {
                    "parameters": [{"name": "q", "in": "query", "required": True}],
                    "requestBody": {"required": False},
                }
            }
        },
        "components": {
            "schemas": {
                "Outer": {
                    "type": "object",
                    "properties": {
                        "zeta": {"type": "integer"},
                        "alpha": {"type": "integer"},
                        "required": {"type": "object", "properties": {"b": {}, "a": {}}, "required": ["b", "a"]},
                    },
                    "required": ["zeta", "alpha", "required"],
                },
                "NoProperties": {"required": ["b", "a"]},
            }
        },
    }

    sort_required(document)

    outer = document["components"]["schemas"]["Outer"]
    assert outer["required"] == ["alpha", "required", "zeta"]
    assert outer["properties"]["required"]["required"] == ["a", "b"]
    assert document["components"]["schemas"]["NoProperties"]["required"] == ["b", "a"]
    operation = document["paths"]["/x"]["get"]
    assert operation["parameters"][0]["required"] is True
    assert operation["requestBody"]["required"] is False


class _Base(BaseModel):
    zeta: int
    beta: int


class _Extended(_Base):
    alpha: int


def test_a_subclass_field_is_listed_in_order_with_its_bases() -> None:
    app = FastAPI()

    @app.get("/extended")
    def extended() -> _Extended:  # pragma: no cover - only described
        return _Extended(zeta=0, beta=0, alpha=0)

    install(app)

    assert app.openapi()["components"]["schemas"]["_Extended"]["required"] == ["alpha", "beta", "zeta"]
