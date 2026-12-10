# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for overlay Pydantic schemas."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from src.api.schemas.overlays.overlay_schemas import (
    OverlayCreateResponse,
    OverlayDeleteResponse,
    OverlayListResponse,
    OverlayStatus,
    OverlayUpdateRequest,
    OverlayUpdateResponse,
)

pytestmark = pytest.mark.unit

_NOW = datetime(2024, 6, 1, 12, 0, 0, tzinfo=UTC)

_VALID_OVERLAY_STATUS_DATA = {
    "id": "abc-123",
    "name": "Site Map",
    "url": "/uploads/overlays/map.png",
    "active": True,
    "last_updated": _NOW,
    "nodes_affected": 5,
    "health": "healthy",
    "bounds": {"x1": 0.0, "y1": 0.0, "x2": 1.0, "y2": 1.0},
    "opacity": 0.8,
    "rotation": 45.0,
}


class TestOverlayStatus:
    """Tests for the OverlayStatus response schema."""

    def test_valid_data_is_accepted(self) -> None:
        """All required fields present produce a valid model."""
        model = OverlayStatus(**_VALID_OVERLAY_STATUS_DATA)
        assert model.id == "abc-123"
        assert model.name == "Site Map"
        assert model.active is True
        assert model.nodes_affected == 5
        assert model.health == "healthy"

    def test_opacity_defaults_to_one(self) -> None:
        """opacity defaults to 1.0 when not supplied."""
        data = {k: v for k, v in _VALID_OVERLAY_STATUS_DATA.items() if k != "opacity"}
        model = OverlayStatus(**data)
        assert model.opacity == 1.0

    def test_rotation_defaults_to_zero(self) -> None:
        """rotation defaults to 0 when not supplied."""
        data = {k: v for k, v in _VALID_OVERLAY_STATUS_DATA.items() if k != "rotation"}
        model = OverlayStatus(**data)
        assert model.rotation == 0

    def test_naive_datetime_gets_utc_attached(self) -> None:
        """CamelModel validator attaches UTC to naive datetimes."""
        data = dict(_VALID_OVERLAY_STATUS_DATA)
        data["last_updated"] = datetime(2024, 1, 1, 0, 0, 0)  # noqa: DTZ001 - naive on purpose: the input under test
        model = OverlayStatus(**data)
        assert model.last_updated.tzinfo is not None
        assert model.last_updated.tzinfo == UTC

    def test_missing_required_field_raises(self) -> None:
        """Missing a required field raises ValidationError."""
        data = {k: v for k, v in _VALID_OVERLAY_STATUS_DATA.items() if k != "name"}
        with pytest.raises(ValidationError):
            OverlayStatus(**data)

    def test_camel_case_serialization(self) -> None:
        """Fields are serialized to camelCase in JSON output."""
        model = OverlayStatus(**_VALID_OVERLAY_STATUS_DATA)
        dumped = model.model_dump(by_alias=True)
        assert "lastUpdated" in dumped
        assert "nodesAffected" in dumped
        assert "last_updated" not in dumped


class TestOverlayListResponse:
    """Tests for OverlayListResponse."""

    def test_empty_list_is_valid(self) -> None:
        """An empty overlays list is a valid response."""
        model = OverlayListResponse(overlays=[], total_count=0)
        assert model.total_count == 0
        assert model.overlays == []

    def test_single_overlay(self) -> None:
        """A list with one overlay serializes correctly."""
        overlay = OverlayStatus(**_VALID_OVERLAY_STATUS_DATA)
        model = OverlayListResponse(overlays=[overlay], total_count=1)
        assert model.total_count == 1
        assert len(model.overlays) == 1

    def test_total_count_camel_serialization(self) -> None:
        """total_count serializes as totalCount."""
        model = OverlayListResponse(overlays=[], total_count=3)
        dumped = model.model_dump(by_alias=True)
        assert "totalCount" in dumped
        assert dumped["totalCount"] == 3


class TestOverlayCreateResponse:
    """Tests for OverlayCreateResponse."""

    def test_valid_create_response(self) -> None:
        """All required fields produce a valid create response."""
        model = OverlayCreateResponse(
            id="xyz-456",
            url="/uploads/overlays/new.png",
            status="created",
            message="Overlay uploaded successfully",
        )
        assert model.id == "xyz-456"
        assert model.status == "created"

    def test_missing_id_raises(self) -> None:
        """Missing id raises ValidationError."""
        with pytest.raises(ValidationError):
            OverlayCreateResponse(
                url="/uploads/overlays/x.png",
                status="created",
                message="ok",
            )


class TestOverlayUpdateRequest:
    """Tests for OverlayUpdateRequest."""

    def test_all_optional_fields_none(self) -> None:
        """All fields are optional — empty update request is valid."""
        model = OverlayUpdateRequest()
        assert model.enabled is None
        assert model.priority is None
        assert model.parameters is None

    def test_partial_update_with_enabled(self) -> None:
        """Only enabled set is a valid request."""
        model = OverlayUpdateRequest(enabled=False)
        assert model.enabled is False
        assert model.priority is None

    def test_priority_accepts_boundary_values(self) -> None:
        """priority=0 and priority=100 are both valid."""
        low = OverlayUpdateRequest(priority=0)
        high = OverlayUpdateRequest(priority=100)
        assert low.priority == 0
        assert high.priority == 100

    def test_priority_below_minimum_raises(self) -> None:
        """priority < 0 fails validation."""
        with pytest.raises(ValidationError):
            OverlayUpdateRequest(priority=-1)

    def test_priority_above_maximum_raises(self) -> None:
        """priority > 100 fails validation."""
        with pytest.raises(ValidationError):
            OverlayUpdateRequest(priority=101)

    def test_parameters_accepts_arbitrary_dict(self) -> None:
        """parameters field accepts an arbitrary dict."""
        model = OverlayUpdateRequest(parameters={"key": "value", "num": 42})
        assert model.parameters == {"key": "value", "num": 42}


class TestOverlayUpdateResponse:
    """Tests for OverlayUpdateResponse."""

    def test_valid_update_response(self) -> None:
        """Valid update response stores all fields."""
        model = OverlayUpdateResponse(
            status="updated",
            message="Overlay updated",
            updated_fields=["opacity", "rotation"],
        )
        assert model.status == "updated"
        assert model.updated_fields == ["opacity", "rotation"]

    def test_empty_updated_fields_is_valid(self) -> None:
        """An empty updated_fields list is valid (no-op update)."""
        model = OverlayUpdateResponse(
            status="updated",
            message="Nothing changed",
            updated_fields=[],
        )
        assert model.updated_fields == []

    def test_updated_fields_camel_serialization(self) -> None:
        """updated_fields serializes as updatedFields."""
        model = OverlayUpdateResponse(
            status="ok",
            message="done",
            updated_fields=["opacity"],
        )
        dumped = model.model_dump(by_alias=True)
        assert "updatedFields" in dumped


class TestOverlayDeleteResponse:
    """Tests for OverlayDeleteResponse."""

    def test_valid_delete_response(self) -> None:
        """Delete response requires only status."""
        model = OverlayDeleteResponse(status="deleted")
        assert model.status == "deleted"

    def test_missing_status_raises(self) -> None:
        """Missing status raises ValidationError."""
        with pytest.raises(ValidationError):
            OverlayDeleteResponse()
