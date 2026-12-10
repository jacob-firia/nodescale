# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture invariant: the gateway publishes sync judgments, not raw counters.

Whether a write has been outstanding too long is a question with exactly one
right answer per device, and the gateway is the only party that knows the poll
interval it is actually running. When it publishes a counter instead of a
verdict, every consumer has to re-derive the threshold, and they drift: a
property reads STUCK on one screen and merely pending on another, from the same
response. ``stuck`` and ``reason`` exist so that the answer is computed once.

``polls_since_sent`` was the counter that made the point. It rode every judged
block over HTTP, the Advanced Property Editor branched on it — and nothing in
the gateway ever incremented it, so the branch was reading a permanent zero.
Deleting it is not enough on its own: the field name is short and obvious, and
the generated frontend client would hand it straight back to the code that used
to read it the moment it reappeared on the wire. So this sweeps for it.

If a future surface genuinely needs to say "this write is overdue", the field to
add is a judgment, not a tally.
"""

from __future__ import annotations

from pathlib import Path

RETIRED_COUNTERS = ("polls_since_sent", "pollsSinceSent")

_GATEWAY_SERVER = Path(__file__).resolve().parents[3]
_SRC = _GATEWAY_SERVER / "src"
_SNAPSHOT_DIR = _GATEWAY_SERVER / "tests" / "snapshots"


def _product_snapshots() -> list[Path]:
    """Every product's OpenAPI snapshot, one file per product.

    There is no single ``openapi.json``: each product's composition root
    serializes its own app to ``<product>.openapi.json``. A sweep that read only
    one of them would let the counter come back on any other product's wire.
    """
    return sorted(_SNAPSHOT_DIR.glob("*.openapi.json"))


def _offenders(root: Path, pattern: str = "**/*.py") -> list[str]:
    hits: list[str] = []
    for path in sorted(root.glob(pattern)):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for name in RETIRED_COUNTERS:
            if name in text:
                hits.append(f"{path.relative_to(_GATEWAY_SERVER)}: {name}")
                break
    return hits


def test_no_raw_sync_counter_in_the_source_tree() -> None:
    offenders = _offenders(_SRC)
    assert offenders == [], "a retired sync counter is back in src/:\n  " + "\n  ".join(offenders)


def test_the_published_api_surface_carries_no_raw_sync_counter() -> None:
    """The snapshot is what the frontend client is generated from, so a field
    that survives here is a field the frontend can read whether or not any
    Python still references it."""
    snapshots = _product_snapshots()
    assert snapshots, (
        f"no *.openapi.json under {_SNAPSHOT_DIR} -- this sweep would pass on an "
        "empty set and say nothing about what the gateway publishes"
    )

    found: list[str] = []
    for snapshot in snapshots:
        text = snapshot.read_text(encoding="utf-8")
        found += [f"{snapshot.name}: {name}" for name in RETIRED_COUNTERS if name in text]
    assert found == [], "an OpenAPI snapshot still publishes a retired sync counter:\n  " + "\n  ".join(found)
