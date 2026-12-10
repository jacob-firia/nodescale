# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for src/core/devices/rules/geo.py.

Covers the auto-commission name allocator `get_next_node_name`. It is
`max(parsed integer suffix of existing N-<n> names) + 1`, which is robust to row
deletion short of removing the highest-numbered row; a count-based allocator
(`count(node-* rows) + 1`) would reuse a name whenever a node-* row was
deleted between two auto-commission events, giving two nodes one name.
"""

from __future__ import annotations

import pytest

from src.core.devices.rules.geo import get_next_node_name

pytestmark = pytest.mark.unit


class TestGetNextNodeName:
    """Tests for the max-suffix-based auto-commission name allocator."""

    def test_empty_returns_wp_1(self) -> None:
        assert get_next_node_name([]) == "N-1"

    def test_single_wp_1_returns_wp_2(self) -> None:
        assert get_next_node_name(["N-1"]) == "N-2"

    def test_with_gaps_returns_max_plus_one(self) -> None:
        # The key case: N-2, N-4, N-5, N-6 are "gaps" but the
        # allocator does NOT reuse them. This is intentional — reusing the
        # numeric suffix of a previously-allocated name would give two
        # nodes the same name.
        assert get_next_node_name(["N-1", "N-3", "N-7"]) == "N-8"

    def test_ignores_non_matching_names(self) -> None:
        # User renames like 'ENV-Lab1', 'LAB-2', 'bad_node', 'SENSOR-1'
        # do not participate in the N-<n> allocator — they're outside the
        # auto-commission namespace.
        assert get_next_node_name(["ENV-Lab1", "LAB-2", "bad_node", "SENSOR-1"]) == "N-1"

    def test_mixed_names(self) -> None:
        # When auto-allocated and renamed names coexist, only the N-<n> names
        # influence the result.
        assert get_next_node_name(["N-1", "ENV-Lab1", "N-5"]) == "N-6"

    def test_handles_none_names(self) -> None:
        # NodeConfig.name is `str | None` — None entries must be skipped
        # without raising. The store has a Nullable name column in the ORM.
        assert get_next_node_name(["N-3", None, "N-1"]) == "N-4"

    def test_handles_empty_string_names(self) -> None:
        # Empty strings are also skipped (treated as missing).
        assert get_next_node_name(["N-2", "", "N-1"]) == "N-3"

    def test_case_sensitivity(self) -> None:
        # Pattern is case-sensitive (anchored on literal 'WP-'). Lowercase
        # 'node-5' does NOT participate in the max computation. This is
        # intentional — the rename UI's check_duplicate_name uses
        # case-insensitive comparison, but the allocator's pattern is the
        # exact literal it emits (`f"N-{n}"`), so case-folding here would
        # only matter if user input collided, which is the rename path's
        # concern, not the allocator's.
        assert get_next_node_name(["node-5"]) == "N-1"

    def test_high_number_suffix(self) -> None:
        # No overflow concerns at realistic fleet sizes; Python ints are
        # unbounded. Sanity check that a four-digit suffix increments
        # correctly.
        assert get_next_node_name(["N-9999"]) == "N-10000"

    def test_invalid_suffix_ignored(self) -> None:
        # The regex requires `\d+` after `N-`. Non-numeric, decimal, and
        # negative-looking suffixes are not N-<n> names.
        assert get_next_node_name(["WP-foo", "N-1.5", "WP--3"]) == "N-1"

    def test_returns_max_plus_one_when_highest_is_renamed_away(self) -> None:
        # If N-5 is renamed to 'ENV-Lab1', the next auto-commission
        # sees only N-1..N-4 and allocates N-5 again. This is the one
        # edge case the allocator does NOT cover — uniqueness is the
        # caller's defense-in-depth concern (see auto_commission.py's
        # bump-until-unique loop). The allocator's contract is
        # "strictly-greater than every N-<n> currently present", not
        # "strictly-greater than every N-<n> ever allocated".
        assert get_next_node_name(["N-1", "N-2", "N-3", "N-4"]) == "N-5"

    def test_consumes_iterable_once(self) -> None:
        # Args is documented as `Iterable[str | None]` and consumed once.
        # Verify with a generator (which can only be iterated once).
        def names() -> object:
            yield "N-1"
            yield "N-3"

        assert get_next_node_name(names()) == "N-4"  # type: ignore[arg-type]

    def test_duplicate_input_safe(self) -> None:
        # Defensive: callers pass a set, but if a list with duplicates
        # arrived, the allocator should still return the correct max+1.
        assert get_next_node_name(["N-2", "N-2", "N-2"]) == "N-3"
