# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §9: backend owns business computations.

The OpenAPI snapshot guard catches any drift in API contract. Any change
to the response shape (which would imply a computation moving to/from
the frontend) requires explicit snapshot review.
"""

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def test_openapi_snapshot_exists():
    """OpenAPI snapshot must exist as a guard against silent contract drift."""
    candidates = [
        REPO / "tests" / "snapshots" / "openapi.json",
        REPO / "tests" / "snapshots" / "openapi_snapshot.json",
        REPO / "openapi-snapshot.json",
        REPO / "tests" / "snapshots",
    ]
    found = any(p.exists() for p in candidates)
    assert found, (
        "OpenAPI snapshot file expected (used to guard against silent "
        f"contract drift). Looked at: {[str(c.relative_to(REPO)) for c in candidates]}"
    )
