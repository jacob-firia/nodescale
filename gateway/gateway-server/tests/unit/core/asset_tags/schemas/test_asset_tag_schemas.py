# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Validator tests for the asset-tag Pydantic schemas."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import AssetTagPosition

pytestmark = pytest.mark.unit


class TestAssetTagPosition:
    def test_accepts_n_anchors_one(self) -> None:
        position = AssetTagPosition(
            lat=10.0,
            lng=20.0,
            uncertainty_m=0.0,
            n_anchors=1,
            method="single_anchor_proximity",
        )
        assert position.n_anchors == 1
        assert position.method == "single_anchor_proximity"

    def test_accepts_n_anchors_two_with_weighted_centroid(self) -> None:
        position = AssetTagPosition(
            lat=10.0,
            lng=20.0,
            uncertainty_m=12.5,
            n_anchors=2,
            method="weighted_centroid",
        )
        assert position.method == "weighted_centroid"

    def test_rejects_n_anchors_zero(self) -> None:
        with pytest.raises(ValidationError):
            AssetTagPosition(
                lat=10.0,
                lng=20.0,
                uncertainty_m=0.0,
                n_anchors=0,
                method="single_anchor_proximity",
            )

    def test_rejects_unknown_method_literal(self) -> None:
        with pytest.raises(ValidationError):
            AssetTagPosition(
                lat=10.0,
                lng=20.0,
                uncertainty_m=0.0,
                n_anchors=1,
                method="trilateration_lsq",  # type: ignore[arg-type]
            )

    def test_rejects_negative_uncertainty(self) -> None:
        with pytest.raises(ValidationError):
            AssetTagPosition(
                lat=10.0,
                lng=20.0,
                uncertainty_m=-1.0,
                n_anchors=1,
                method="single_anchor_proximity",
            )

    def test_default_method_is_weighted_centroid(self) -> None:
        position = AssetTagPosition(lat=10.0, lng=20.0, uncertainty_m=5.0, n_anchors=2)
        assert position.method == "weighted_centroid"
