# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""No response of the reference application carries a secret.

A product composed with packs runs its own copy over its snapshot, with its
tests, reusing ``_secret_fields``. A failure names ``<schema>.<property>``: drop
the field from the response, replace it with a boolean ``*_set`` flag, or,
when it is not a credential, add it to ``ALLOWED`` with the reason.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.snapshots._helpers import require_snapshot, snapshot_path
from tests.snapshots._secret_fields import secret_fields

pytestmark = pytest.mark.unit

PRODUCT = "demo"


def _spec(*props: tuple[str, dict[str, Any]], request_only: dict[str, Any] | None = None) -> dict[str, Any]:
    """A document whose one GET returns ``Out`` with *props*, and whose one POST takes ``In``."""
    return {
        "paths": {
            "/api/v1/thing": {
                "get": {
                    "responses": {
                        "200": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Out"}}}}
                    }
                },
                "post": {
                    "requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/In"}}}},
                    "responses": {"204": {"description": "saved"}},
                },
            }
        },
        "components": {
            "schemas": {
                "Out": {"type": "object", "properties": dict(props)},
                "In": {"type": "object", "properties": request_only or {}},
            }
        },
    }


def test_no_response_in_the_snapshot_carries_a_secret() -> None:
    path = snapshot_path(PRODUCT)
    require_snapshot(path)
    assert secret_fields(json.loads(path.read_text(encoding="utf-8"))) == []


def test_a_response_property_named_like_a_secret_fails() -> None:
    assert secret_fields(_spec(("apiKey", {"type": "string"}))) == ["Out.apiKey"]


def test_a_nested_secret_is_found_through_refs_and_lists() -> None:
    spec = _spec(("items", {"type": "array", "items": {"$ref": "#/components/schemas/Inner"}}))
    spec["components"]["schemas"]["Inner"] = {"type": "object", "properties": {"clientSecret": {"type": "string"}}}
    assert secret_fields(spec) == ["Inner.clientSecret"]


def test_a_boolean_presence_flag_passes() -> None:
    assert secret_fields(_spec(("passwordSet", {"type": "boolean"}))) == []


def test_a_presence_flag_that_is_not_boolean_fails() -> None:
    assert secret_fields(_spec(("passwordSet", {"type": "string"}))) == ["Out.passwordSet"]


def test_a_request_only_schema_may_carry_a_password() -> None:
    assert secret_fields(_spec(request_only={"password": {"type": "string"}})) == []


def test_an_allowed_property_passes_only_on_its_own_schema() -> None:
    spec = _spec(("token", {"type": "string"}))
    assert secret_fields(spec) == ["Out.token"]
    spec["components"]["schemas"]["NodeLogRecord"] = spec["components"]["schemas"].pop("Out")
    spec["paths"]["/api/v1/thing"]["get"]["responses"]["200"]["content"]["application/json"]["schema"] = {
        "$ref": "#/components/schemas/NodeLogRecord"
    }
    assert secret_fields(spec) == []
