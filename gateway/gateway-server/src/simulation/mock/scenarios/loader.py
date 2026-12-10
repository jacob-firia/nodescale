# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Scenario loader for YAML scenario files."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import yaml

from src.simulation.mock.scenarios.schema import ScenarioConfig, ScenarioListItem, ScenarioNodeConfig

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

log = logging.getLogger(__name__)

# The composed packs' scenario folders (``PackRegistration.mock_scenarios``),
# searched after the core's own. ``NodeFactory.compose`` sets them for the
# product it composes, so every loader in the process sees the same product.
_pack_scenario_dirs: list[Path] = []


def set_pack_scenario_dirs(dirs: Iterable[Path]) -> None:
    """Record the composed packs' scenario folders (replacing any earlier set)."""
    _pack_scenario_dirs[:] = list(dirs)


class ScenarioLoader:
    """Loads scenarios from YAML files and builtin definitions."""

    def __init__(self, custom_scenarios_dir: Path | None = None):
        """Initialize ScenarioLoader.

        Args:
            custom_scenarios_dir: Optional directory for custom scenarios.
        """
        self._builtin_dir = Path(__file__).parent / "builtin"
        self._custom_dir = custom_scenarios_dir

    def list_scenarios(self) -> list[ScenarioListItem]:
        """List all available scenarios.

        Returns:
            List of scenario summaries.
        """
        scenarios = []

        # Load builtin scenarios: the core's, then the composed packs'
        for builtin_dir in self._builtin_dirs():
            for yaml_file in builtin_dir.glob("*.yaml"):
                try:
                    config = self._load_yaml(yaml_file)
                    scenarios.append(
                        ScenarioListItem(
                            name=config.name,
                            description=config.description,
                            node_count=config.get_total_node_count(),
                            source="builtin",
                        )
                    )
                except Exception as e:  # noqa: BLE001
                    log.warning(f"Failed to load builtin scenario {yaml_file}: {e}")

        # Load custom scenarios
        if self._custom_dir and self._custom_dir.exists():
            for yaml_file in self._custom_dir.glob("*.yaml"):
                try:
                    config = self._load_yaml(yaml_file)
                    scenarios.append(
                        ScenarioListItem(
                            name=config.name,
                            description=config.description,
                            node_count=config.get_total_node_count(),
                            source="custom",
                        )
                    )
                except Exception as e:  # noqa: BLE001
                    log.warning(f"Failed to load custom scenario {yaml_file}: {e}")

        return scenarios

    def load_scenario(self, name: str) -> ScenarioConfig:
        """Load a scenario by name.

        Args:
            name: Scenario name (file stem without .yaml)

        Returns:
            Loaded scenario configuration.

        Raises:
            FileNotFoundError: If scenario not found.
        """
        # Check builtin first: the core's, then the composed packs'
        for builtin_dir in self._builtin_dirs():
            builtin_path = builtin_dir / f"{name}.yaml"
            if builtin_path.exists():
                return self._load_yaml(builtin_path)

        # Check custom
        if self._custom_dir:
            custom_path = self._custom_dir / f"{name}.yaml"
            if custom_path.exists():
                return self._load_yaml(custom_path)

        raise FileNotFoundError(f"Scenario '{name}' not found")

    def _builtin_dirs(self) -> list[Path]:
        """The core's builtin folder, then each composed pack's, that exist."""
        return [d for d in (self._builtin_dir, *_pack_scenario_dirs) if d.exists()]

    def _load_yaml(self, path: Path) -> ScenarioConfig:
        """Load and validate a YAML scenario file.

        Args:
            path: Path to YAML file.

        Returns:
            Validated scenario configuration.
        """
        with path.open() as f:
            data = yaml.safe_load(f)

        scenario = ScenarioConfig(**data)
        validate_initial_observations(scenario)
        return scenario

    def get_builtin_names(self) -> list[str]:
        """Get list of builtin scenario names.

        Returns:
            List of scenario names (file stems).
        """
        if not self._builtin_dir.exists():
            return []
        return [f.stem for f in self._builtin_dir.glob("*.yaml")]


class ScenarioError(ValueError):
    """Raised when a scenario configuration is internally inconsistent."""


class _ExpandedNode(NamedTuple):
    """One row from `_iter_expanded_nodes`: the device ID and its source ScenarioNodeConfig."""

    device_id: str
    node_config: ScenarioNodeConfig


def _iter_expanded_nodes(scenario: ScenarioConfig) -> Iterator[_ExpandedNode]:
    """Yield each (device_id, node_config) pair the scenario will instantiate.

    Mirrors `MockNetwork._create_nodes_from_scenario` exactly so cross-reference
    validation matches the IDs that actually get instantiated:
      - If `node_config.device_id` is set and `count == 1`, that explicit name wins
      - Patterns containing "tst_node" use a 1-indexed global counter across all
        NodeConfigs in the scenario (CoAP ports are derived from "tst_node-N")
      - All other patterns use a 0-indexed per-ScenarioNodeConfig counter

    If the production logic changes, this generator AND
    `MockNetwork._create_nodes_from_scenario` must update together.
    """
    fleet_index = 0
    for node_config in scenario.nodes:
        for i in range(node_config.count):
            if node_config.device_id and node_config.count == 1:
                device_id = node_config.device_id
            elif "tst_node" in node_config.id_pattern:
                device_id = node_config.id_pattern.format(i=fleet_index + 1)
            else:
                device_id = node_config.id_pattern.format(i=i)
            yield _ExpandedNode(device_id=device_id, node_config=node_config)
            fleet_index += 1


def expand_scenario_node_ids(scenario: ScenarioConfig) -> list[str]:
    """Compute the post-expansion list of node IDs the scenario will produce."""
    return [n.device_id for n in _iter_expanded_nodes(scenario)]


def validate_initial_observations(scenario: ScenarioConfig) -> None:
    """Verify cross-references in initial_observations resolve correctly.

    Raises ScenarioError on any inconsistency. Raw-MAC observations
    (tag is int) are skipped — they're auto-registered into world_tags
    at MockNetwork init time.
    """
    # Single pass over expanded nodes builds both lookups.
    expanded_ids: set[str] = set()
    scanning_by_id: dict[str, bool] = {}
    for expanded in _iter_expanded_nodes(scenario):
        expanded_ids.add(expanded.device_id)
        scanning_by_id[expanded.device_id] = bool(expanded.node_config.config.get("tag_scanning", False))

    known_names = {t.name for t in scenario.world_tags if t.name is not None}

    for device_id, observations in scenario.initial_observations.items():
        if device_id not in expanded_ids:
            raise ScenarioError(
                f"initial_observations references unknown node '{device_id}'; " f"known nodes: {sorted(expanded_ids)}"
            )
        if not scanning_by_id.get(device_id, False):
            raise ScenarioError(f"node '{device_id}' has tag_scanning=false but has observations")
        for obs in observations:
            if isinstance(obs.tag, str) and obs.tag not in known_names:
                raise ScenarioError(
                    f"observation on '{device_id}' references unknown tag name "
                    f"'{obs.tag}'; register it in world_tags or pass a raw MAC"
                )
