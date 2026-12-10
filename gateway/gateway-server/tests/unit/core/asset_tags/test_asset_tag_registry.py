# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AssetTagRegistry.clear and codec-format MAC ingestion.

Verifies that:
- clear() drops every tag from the in-memory registry
- clear() on an empty registry is a no-op (does not raise)
- ingest() accepts MAC strings in the codec-emitted ``aa:bb:cc:dd:ee:ff`` form
  (the wire codec normalises ``tagctl.tag_mac`` to formatted strings before
  the handler runs; without parsing them here every poll silently dropped).
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry

pytestmark = pytest.mark.unit

_T0 = datetime.fromtimestamp(1_000.0, tz=UTC)


def test_clear_empties_the_registry() -> None:
    """clear() drops every tag from the in-memory registry."""
    registry = AssetTagRegistry()
    # Ingest a tag via the standard ingest() entry point so we exercise the
    # real population path, not a private setter.
    registry.ingest(
        "tst_node-2",
        {
            "tag_count": 1,
            "tag_mac": [0xABCDEF010001],
            "tag_rssi": [-65.0],
        },
        _T0,
    )
    assert len(registry) == 1

    registry.clear()

    assert len(registry) == 0
    assert registry.all_tags() == []


def test_clear_is_idempotent() -> None:
    """Calling clear() on an empty registry is a no-op (does not raise)."""
    registry = AssetTagRegistry()
    registry.clear()
    registry.clear()
    assert len(registry) == 0


def test_ingest_accepts_codec_format_mac_string() -> None:
    """``tag_mac`` arriving as ``"aa:bb:cc:dd:ee:ff"`` strings is parsed back to int.

    The wire codec's ``_INBOUND_RULES`` formats every ``tagctl.tag_mac`` array
    element with ``_format_mac48`` before the asset-tag handler runs, so the
    payload landing in ``ingest`` carries strings — not the raw uint64 the wire
    type would suggest. Until this was wired in, every live poll silently
    skipped its observations because the registry only accepted ints.
    """
    registry = AssetTagRegistry()
    registry.ingest(
        "tst_node-2",
        {
            "tag_count": 1,
            "tag_mac": ["ab:cd:ef:01:00:01"],
            "tag_rssi": [-65.0],
        },
        _T0,
    )

    tags = registry.all_tags()
    assert len(tags) == 1
    assert tags[0].mac == 0xABCDEF010001
    assert tags[0].last_seen_by == "tst_node-2"


def test_ingest_skips_unparseable_mac_strings() -> None:
    """Strings that don't match the codec's MAC48 grammar are dropped, not raised.

    Mirrors the int=0 sentinel and NaN-rssi behaviour: malformed slots in a
    parallel array are ignored so the rest of the payload can still land.
    """
    registry = AssetTagRegistry()
    registry.ingest(
        "tst_node-2",
        {
            "tag_count": 2,
            "tag_mac": ["not-a-mac", "ab:cd:ef:01:00:01"],
            "tag_rssi": [-65.0, -70.0],
        },
        _T0,
    )

    tags = registry.all_tags()
    assert len(tags) == 1
    assert tags[0].mac == 0xABCDEF010001
