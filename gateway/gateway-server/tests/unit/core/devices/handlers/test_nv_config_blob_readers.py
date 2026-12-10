# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What is still allowed to touch the nv_config blob, and what the table owns.

The blob answers no question about a device's configuration: position, the
commissioning seed, the debug NV view and the asset-tag anchors all read the
per-property sync table, and nothing re-pushes the whole blob on restart. What
touches ``nv_config`` is the write path that maintains the column.

This is a guard, not a description. A new query-side reader of the blob would
reintroduce the split-brain the table exists to end -- two stores of the same
fact, drifting apart -- so it fails here rather than on a running gateway.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.core.devices.records import PropertySyncEntry
from src.core.devices.use_cases.handlers.property_sync_handler import build_snapshot

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[5] / "src"

# Modules that maintain the column or replay it, keyed to why they are exempt.
_ALLOWED = {
    # Writes the blob alongside the table until the column is dropped.
    "core/devices/use_cases/commands/set_device_properties.py",
    # Merges reported values into the blob; the table's reported side is fed
    # by property_sync_handler instead.
    "core/devices/use_cases/handlers/nv_config_handler.py",
    # Prunes feature sets the firmware no longer has.
    "core/devices/use_cases/handlers/feature_mask_prune_handler.py",
    # The column mapping itself.
    "infrastructure/store/persistence.py",
    # Dev-only fleet reset.
    "api/routers/dev_mocknet_routes.py",
}


# ``.nv_config`` as a whole attribute: excludes ``.nv_config_updated_at`` (a
# different column) and ``.nv_config_handler`` (a module path in an import).
_BLOB_ATTR = re.compile(r"\.nv_config(?![a-z0-9_])")
# The same name inside reST double backticks is documentation, not a read.
_IN_PROSE = re.compile(r"``[^`]*\.nv_config[^`]*``")


def _modules_touching_the_blob() -> set[str]:
    """Every src module with a real code reference to ``NodeConfig.nv_config``."""
    found: set[str] = set()
    for path in _SRC.rglob("*.py"):
        for raw in path.read_text().splitlines():
            code = _IN_PROSE.sub("", raw.split("#", 1)[0])
            if _BLOB_ATTR.search(code):
                found.add(str(path.relative_to(_SRC)))
                break
    return found


def test_no_new_reader_of_the_blob_appears() -> None:
    unexpected = _modules_touching_the_blob() - _ALLOWED
    assert not unexpected, (
        "These modules read or write NodeConfig.nv_config but are not on the "
        f"maintenance/replay list: {sorted(unexpected)}. Device configuration is "
        "answered from the per-property sync table -- use "
        "node_queries.get_nv_view, or the snapshot's desired_config() / "
        "reported_config(). If this module genuinely maintains the column, add it "
        "to _ALLOWED with the reason."
    )


def test_the_allow_list_has_not_gone_stale() -> None:
    """An entry that no longer touches the blob should be removed, not kept.

    The list is the record of what still has to retire with the column; a
    stale entry makes that job look bigger than it is.
    """
    stale = _ALLOWED - _modules_touching_the_blob()
    assert not stale, f"These modules no longer touch nv_config; drop them from _ALLOWED: {sorted(stale)}"


class TestCancelAndPrune:
    def test_cancel_clears_the_target_and_leaves_the_device_report(self) -> None:
        """Cancelling is withdrawing an intent, not forgetting what the device said.

        The PropertySyncManager entry goes, so the next snapshot carries no
        desired value -- but the device is still reporting whatever it holds,
        and that stays visible. An operator who cancels a write should still be
        able to see what the device is actually running.
        """
        reported = {"envsns": {"sample_interval": 1}}

        # Before: an operator target the device has not taken.
        before = build_snapshot("N-1", {"envsns": {"sample_interval": _state(2)}}, reported)
        assert before.get("envsns", "sample_interval").desired == 2

        # After cancel the PSM entry is gone; the device still reports.
        after = build_snapshot("N-1", {}, reported)
        entry = after.get("envsns", "sample_interval")
        assert entry is not None, "cancelling erased the device's reported value too"
        assert entry.desired is None
        assert entry.reported == 1

    def test_a_pruned_feature_set_leaves_the_snapshot_entirely(self) -> None:
        """A feature set the firmware dropped stops being tracked.

        Otherwise its rows sit in the table forever and the restart replay
        keeps offering them to a device whose firmware no longer has them.
        """
        pruned = build_snapshot("N-1", {}, {})

        assert pruned.entries == {}


def _state(value: object) -> object:
    from src.core.devices.use_cases.commands.commands_domain import PropertySyncState, SyncStatus
    from src.mesh.feature_encoder import PropAccess

    return PropertySyncState(desired=value, sync_status=SyncStatus.PENDING, access=PropAccess.RW_NV)


def test_a_reported_only_entry_is_not_mistaken_for_intent() -> None:
    """The distinction the table exists to make, stated once directly."""
    entry = PropertySyncEntry(reported=5)

    assert entry.reported == 5
    assert not entry.has_desired()
