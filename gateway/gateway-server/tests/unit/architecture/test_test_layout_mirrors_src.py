# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per project convention, tests/unit/ should mirror src/ structure.

tests/unit/ follows the hexagonal src/ layout: {core, mesh, api, cli,
infrastructure, simulation, architecture, shared}.

The names domain, application and interfaces are not allowed.
"""

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
UNIT = REPO / "tests" / "unit"

EXPECTED_TOP_LEVEL = frozenset(
    {
        "core",
        "mesh",
        "api",
        "cli",
        "infrastructure",
        "simulation",
        "architecture",
        "shared",
        # Mirrors src/composition/ -- the reference application's root and
        # the pack contract.
        "composition",
        # Mirrors src/packs/ -- the packs this repository ships.
        "packs",
        # Mirrors src/testing/ -- the test support the framework ships.
        "testing",
        # Mirrors gateway-server/scripts/ -- operator tooling that lives as a
        # sibling of src/, not a hexagon layer (diff_loss_probe.py,
        # verify_twin_freshness.py, diff_openapi.py). Same rationale as
        # "shared" above: this set is the canonical list of
        # top-level test areas, not strictly the src/ layer names.
        "scripts",
        # Mirrors firmware/tools/ -- the device-manifest tool and the
        # firmware build script, which the gateway's Python test harness
        # checks because firmware/ has none of its own.
        "firmware_tools",
    }
)

# Legacy directory names that must not appear under tests/unit/.
BANNED_NAMES = frozenset({"domain", "application", "interfaces"})


def test_no_legacy_features_test_directory():
    assert not (
        UNIT / "features"
    ).exists(), "tests/unit/features/ has been removed; tests live under their canonical layer"


def test_no_legacy_infra_test_directory():
    assert not (UNIT / "infra").exists(), "tests/unit/infra/ was renamed to tests/unit/infrastructure/"


def test_no_legacy_business_test_directory():
    assert not (UNIT / "business").exists(), "tests/unit/business/ was redistributed across the canonical layers"


def test_no_legacy_services_test_directory():
    assert not (UNIT / "services").exists(), "tests/unit/services/ removed"


def test_no_legacy_layer_directories():
    """Banned legacy top-level names must not reappear under tests/unit/."""
    present = {d.name for d in UNIT.iterdir() if d.is_dir() and not d.name.startswith((".", "_"))}
    found = present & BANNED_NAMES
    assert not found, (
        f"Legacy layer directories found under tests/unit/: {sorted(found)}. "
        "Use git mv to relocate them into the hexagonal layout "
        "(core/, mesh/, api/, cli/)."
    )


def test_top_level_test_dirs_match_src_layers():
    actual = {
        d.name for d in UNIT.iterdir() if d.is_dir() and not d.name.startswith(".") and not d.name.startswith("_")
    }
    extra = actual - EXPECTED_TOP_LEVEL - {"__pycache__"}
    assert not extra, (
        f"Unexpected top-level directories under tests/unit/: {sorted(extra)}. "
        f"Allowed: {sorted(EXPECTED_TOP_LEVEL)}"
    )


def test_simulation_test_directory_exists_and_is_populated():
    """tests/unit/simulation/ must exist and contain at least one test_*.py file.

    Simulation tests mirror src/simulation/. This test guards against the
    directory being empty or absent.
    """
    sim_dir = UNIT / "simulation"
    assert sim_dir.exists(), "tests/unit/simulation/ does not exist; the simulation tests belong there"
    assert sim_dir.is_dir(), "tests/unit/simulation/ exists but is not a directory"
    test_files = list(sim_dir.rglob("test_*.py"))
    assert test_files, (
        "tests/unit/simulation/ exists but contains no test_*.py files; "
        "the simulation tests belong there"
    )
