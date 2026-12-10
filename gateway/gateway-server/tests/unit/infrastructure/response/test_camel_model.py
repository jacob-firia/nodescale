# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for CamelModel base class serialization behavior."""

import pytest

from src.core.shared.schemas.camel_model import CamelModel


class SampleModel(CamelModel):
    """Test model for verifying camelCase serialization."""

    user_id: str
    created_at: str
    is_active: bool = True


@pytest.mark.unit
def test_camel_serialization() -> None:
    """Verify CamelModel serializes to camelCase."""
    obj = SampleModel(user_id="123", created_at="2024-01-01")

    # model_dump with by_alias=True gives camelCase
    data = obj.model_dump(by_alias=True)
    assert "userId" in data
    assert "createdAt" in data
    assert "isActive" in data
    assert "user_id" not in data


@pytest.mark.unit
def test_camel_deserialization_accepts_both() -> None:
    """Verify CamelModel accepts both snake_case and camelCase input."""
    # Snake case input (from internal Python code)
    obj1 = SampleModel(user_id="123", created_at="2024-01-01")

    # Camel case input (from frontend requests)
    obj2 = SampleModel.model_validate({"userId": "123", "createdAt": "2024-01-01"})

    assert obj1.user_id == obj2.user_id


@pytest.mark.unit
def test_openapi_schema_uses_camel() -> None:
    """Verify OpenAPI schema generation uses camelCase."""
    schema = SampleModel.model_json_schema(by_alias=True)

    assert "userId" in schema["properties"]
    assert "user_id" not in schema["properties"]
    assert "createdAt" in schema["properties"]
    assert "isActive" in schema["properties"]


@pytest.mark.unit
def test_json_serialization_uses_camel() -> None:
    """Verify JSON serialization uses camelCase aliases."""
    obj = SampleModel(user_id="abc", created_at="2024-06-15")

    json_str = obj.model_dump_json(by_alias=True)
    assert "userId" in json_str
    assert "createdAt" in json_str
    assert "isActive" in json_str
    assert "user_id" not in json_str
