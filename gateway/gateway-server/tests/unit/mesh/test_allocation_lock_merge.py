# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The core's allocation lock merged with each pack's."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.mesh.allocation_lock import load_merged, pack_lock_paths

if TYPE_CHECKING:
    from pathlib import Path

CORE = """\
schema_version: 1
ranges:
  core: { feature_keys: [1, 31] }
feature_sets:
  - { key: 1, name: node, pack: core, status: active, position: 0 }
pack_set_positions:
  buoysn: 7
reserved_pack_positions: [2, 3]
retired_properties:
  node: { 7: inpV }
property_inventory:
  node: { uptime: 4 }
"""

PACK = """\
schema_version: 1
ranges:
  buoy: { feature_keys: [32, 63] }
feature_sets:
  - { key: 40, name: buoysn, pack: buoy, status: active }
  - { key: 41, name: buoyx, pack: buoy, status: active }
property_inventory:
  buoysn: { depth: 1 }
"""


def _tree(tmp_path: Path, pack: str = PACK) -> Path:
    (tmp_path / "shared").mkdir()
    (tmp_path / "shared" / "feature_allocation.lock.yaml").write_text(CORE)
    (tmp_path / "packs" / "buoy").mkdir(parents=True)
    (tmp_path / "packs" / "buoy" / "feature_allocation.lock.yaml").write_text(pack)
    return tmp_path


@pytest.mark.unit
def test_a_pack_lock_joins_the_cores(tmp_path: Path) -> None:
    merged = load_merged(_tree(tmp_path))
    assert merged["ranges"] == {"core": {"feature_keys": [1, 31]}, "buoy": {"feature_keys": [32, 63]}}
    by_name = {e["name"]: e for e in merged["feature_sets"]}
    assert by_name["buoysn"]["position"] == 7  # from the core's position table
    assert "position" not in by_name["buoyx"]  # a pack's new set takes none
    assert merged["property_inventory"] == {"node": {"uptime": 4}, "buoysn": {"depth": 1}}
    assert merged["retired_properties"] == {"node": {7: "inpV"}}


@pytest.mark.unit
def test_a_product_root_adds_its_packs_once(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    assert pack_lock_paths([root, root]) == [(root / "packs" / "buoy" / "feature_allocation.lock.yaml").resolve()]


@pytest.mark.unit
def test_a_set_recorded_twice_is_refused(tmp_path: Path) -> None:
    root = _tree(tmp_path, PACK.replace("buoysn: { depth: 1 }", "node: { uptime: 4 }"))
    with pytest.raises(ValueError, match="property_inventory of 'node' is already recorded"):
        load_merged(root)


@pytest.mark.unit
def test_a_pack_lock_names_its_reserved_bits(tmp_path: Path) -> None:
    root = _tree(tmp_path, PACK + "pack_set_positions:\n  buoyx: 2\n")
    by_name = {e["name"]: e for e in load_merged(root)["feature_sets"]}
    assert by_name["buoyx"]["position"] == 2


@pytest.mark.unit
@pytest.mark.parametrize("claim", ["buoyx: 5", "buoyx: 7", "buoysn: 3"])
def test_a_bit_not_reserved_or_already_held_is_refused(tmp_path: Path, claim: str) -> None:
    root = _tree(tmp_path, PACK + f"pack_set_positions:\n  {claim}\n")
    with pytest.raises(ValueError, match="not reserved for packs, or is already held"):
        load_merged(root)
