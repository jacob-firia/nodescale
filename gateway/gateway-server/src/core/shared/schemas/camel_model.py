# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Base Pydantic models for API schemas.

All API response schemas should inherit from CamelModel to ensure
consistent camelCase JSON serialization for frontend consumption.
"""

from datetime import UTC, datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, model_validator
from pydantic.alias_generators import to_camel

T = TypeVar("T")


def _normalize_naive_datetimes(model: BaseModel) -> None:
    """Attach UTC timezone to any naive datetime fields on a model.

    SQLite strips timezone info on round-trip, producing naive datetimes.
    Since all datetimes in this system are UTC, we re-attach the timezone
    at model construction time so that FastAPI/jsonable_encoder serializes
    them with a timezone suffix, passing Zod's .datetime() validation.
    """
    for name in type(model).model_fields:
        value = getattr(model, name, None)
        if isinstance(value, datetime) and value.tzinfo is None:
            object.__setattr__(model, name, value.replace(tzinfo=UTC))


class CamelModel(BaseModel):
    """
    Base model that serializes field names to camelCase.

    This enables the OpenAPI spec to emit camelCase field names,
    which allows auto-generated TypeScript schemas to match
    frontend conventions.

    Usage:
        class MyResponse(CamelModel):
            user_id: str      # Serializes as "userId"
            created_at: datetime  # Serializes as "createdAt"

    Internal Python code continues using snake_case field names.
    The alias_generator only affects JSON serialization and OpenAPI schema.
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,  # Accept both snake_case and camelCase input
        serialize_by_alias=True,  # Serialize JSON by alias by default
        json_schema_serialization_defaults_required=True,  # Fields with defaults are required in response schema
    )

    @model_validator(mode="after")
    def _ensure_utc_datetimes(self) -> "CamelModel":
        """Ensure all datetime fields carry UTC timezone info."""
        _normalize_naive_datetimes(self)
        return self

    @classmethod
    def model_json_schema(cls, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Override to generate JSON schema using aliases (camelCase)."""
        kwargs.setdefault("by_alias", True)
        return super().model_json_schema(*args, **kwargs)


class CamelGenericModel(BaseModel, Generic[T]):
    """Generic version of CamelModel for parameterized types."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        json_schema_serialization_defaults_required=True,  # Fields with defaults are required in response schema
    )

    @model_validator(mode="after")
    def _ensure_utc_datetimes(self) -> "CamelGenericModel[T]":
        """Ensure all datetime fields carry UTC timezone info."""
        _normalize_naive_datetimes(self)
        return self

    @classmethod
    def model_json_schema(cls, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Override to generate JSON schema using aliases (camelCase)."""
        kwargs.setdefault("by_alias", True)
        return super().model_json_schema(*args, **kwargs)
