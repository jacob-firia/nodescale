# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The generated C is a function of the data model alone.

A wall-clock stamp makes two generations of the same model differ whenever
they straddle a second, so any test comparing two generations (the image
subset tests do) flakes, and every regeneration churns what it writes.
Comparing two generations cannot catch that reliably; looking for the stamp
itself can, on every run.
"""

from __future__ import annotations

import re

import pytest

from src.mesh import features_desc
from src.mesh.feature_codegen import FeatureCodegen

# A clock reading in any form a generator might stamp: a YYYY-MM-DD date, an
# HH:MM:SS time, or an ISO 8601 date-time.
_CLOCK_READING = re.compile(r"\d{4}-\d{2}-\d{2}|\d{2}:\d{2}:\d{2}")


@pytest.mark.parametrize(
    "render",
    [
        lambda reg: FeatureCodegen(reg).generate_header(),
        lambda reg: FeatureCodegen(reg).generate_source(),
    ],
    ids=["features.h", "features.c"],
)
def test_generation_carries_no_clock_reading(render) -> None:
    text = render(features_desc.build_image_registry())
    stamps = _CLOCK_READING.findall(text)
    assert not stamps, f"generated text carries a clock reading: {stamps[:3]}"
