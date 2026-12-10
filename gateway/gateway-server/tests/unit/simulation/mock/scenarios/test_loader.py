# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src.simulation.mock.scenarios.factory import NodeFactory
from src.simulation.mock.scenarios.loader import (
    ScenarioError,
    ScenarioLoader,
    expand_scenario_node_ids,
    validate_initial_observations,
)
from src.simulation.mock.scenarios.schema import ScenarioConfig


@pytest.mark.unit
class TestExpandScenarioNodeIds:
    def test_expands_count_with_id_pattern_zero_indexed(self) -> None:
        # Default branch: 0-indexed per-ScenarioNodeConfig. Mirrors the production
        # path in MockNetwork._create_nodes_from_scenario.
        # model_validate is the Pydantic v2 idiom for validating raw input
        # (YAML-loaded dicts); __init__ is for already-typed values.
        cfg = ScenarioConfig.model_validate(
            {
                "name": "t",
                "nodes": [
                    {
                        "template": "envsensor",
                        "count": 3,
                        "id_pattern": "sensor-{i}",
                        "config": {},
                    }
                ],
            }
        )
        ids = expand_scenario_node_ids(cfg)
        assert ids == ["sensor-0", "sensor-1", "sensor-2"]

    def test_explicit_node_id_when_count_one(self) -> None:
        # device_id short-circuit: when count==1 and device_id is set, use it
        # verbatim regardless of id_pattern. Used by default.yaml scenarios.
        cfg = ScenarioConfig.model_validate(
            {
                "name": "t",
                "nodes": [
                    {
                        "template": "envsensor",
                        "count": 1,
                        "device_id": "tst_node-1",
                        "id_pattern": "ignored-{i}",
                        "config": {},
                    },
                    {
                        "template": "envsensor",
                        "count": 1,
                        "device_id": "tst_node-2",
                        "id_pattern": "ignored-{i}",
                        "config": {},
                    },
                ],
            }
        )
        assert expand_scenario_node_ids(cfg) == ["tst_node-1", "tst_node-2"]

    def test_tst_node_pattern_uses_global_one_indexed_counter(self) -> None:
        # Legacy "tst_node" branch: global counter across all NodeConfigs,
        # 1-indexed. gw_mesh_svc.py derives CoAP ports from "tst_node-N".
        cfg = ScenarioConfig.model_validate(
            {
                "name": "t",
                "nodes": [
                    {
                        "template": "envsensor",
                        "count": 2,
                        "id_pattern": "tst_node-{i}",
                        "config": {},
                    },
                    {
                        "template": "envsensor",
                        "count": 2,
                        "id_pattern": "tst_node-{i}",
                        "config": {},
                    },
                ],
            }
        )
        # Global counter: 1, 2 from first ScenarioNodeConfig; then 3, 4 from second.
        assert expand_scenario_node_ids(cfg) == ["tst_node-1", "tst_node-2", "tst_node-3", "tst_node-4"]


@pytest.mark.unit
class TestValidateInitialObservations:
    def _scenario(self, **extras: Any) -> ScenarioConfig:
        data: dict[str, Any] = {
            "name": "t",
            "nodes": [
                {
                    "template": "envsensor",
                    "count": 1,
                    "id_pattern": "sensor-1",
                    "config": {"tag_scanning": True},
                }
            ],
            "world_tags": [{"name": "welder", "mac": 0xABC}],
            **extras,
        }
        return ScenarioConfig.model_validate(data)

    def test_valid_observations_pass(self) -> None:
        cfg = self._scenario(
            initial_observations={
                "sensor-1": [{"tag": "welder", "rssi": -65}],
            },
        )
        validate_initial_observations(cfg)  # no exception

    def test_unknown_node_id_rejected(self) -> None:
        cfg = self._scenario(
            initial_observations={
                "sensor-99": [{"tag": "welder", "rssi": -65}],
            },
        )
        with pytest.raises(ScenarioError, match="sensor-99"):
            validate_initial_observations(cfg)

    def test_unknown_tag_name_rejected(self) -> None:
        cfg = self._scenario(
            initial_observations={
                "sensor-1": [{"tag": "phantom", "rssi": -65}],
            },
        )
        with pytest.raises(ScenarioError, match="phantom"):
            validate_initial_observations(cfg)

    def test_observation_on_non_scanning_node_rejected(self) -> None:
        cfg = ScenarioConfig.model_validate(
            {
                "name": "t",
                "nodes": [
                    {
                        "template": "envsensor",
                        "count": 1,
                        "id_pattern": "sensor-1",
                        "config": {"tag_scanning": False},  # NOT scanning
                    }
                ],
                "world_tags": [{"name": "welder", "mac": 0xABC}],
                "initial_observations": {
                    "sensor-1": [{"tag": "welder", "rssi": -65}],
                },
            }
        )
        with pytest.raises(ScenarioError, match="tag_scanning"):
            validate_initial_observations(cfg)

    def test_raw_mac_observations_pass_without_world_tag(self) -> None:
        # Observations referencing raw MAC auto-register at load time;
        # validation should not reject them.
        cfg = ScenarioConfig.model_validate(
            {
                "name": "t",
                "nodes": [
                    {
                        "template": "envsensor",
                        "count": 1,
                        "id_pattern": "sensor-1",
                        "config": {"tag_scanning": True},
                    }
                ],
                "initial_observations": {
                    "sensor-1": [{"tag": 0xDEF, "rssi": -65}],
                },
            }
        )
        validate_initial_observations(cfg)  # no exception


@pytest.mark.unit
class TestPackScenarioFolders:
    """A composed pack's ``mock_scenarios`` folder is searched after the core's."""

    @staticmethod
    def _write(folder: Path, name: str, description: str) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.yaml").write_text(
            f"name: {name}\ndescription: {description}\nnodes:\n  - template: envsensor\n    count: 1\n",
            encoding="utf-8",
        )

    def test_a_composed_pack_scenario_is_listed_and_loaded(self, tmp_path: Path) -> None:
        self._write(tmp_path, "pack_only", "from the pack")
        NodeFactory.compose(packs=[SimpleNamespace(mock_templates={}, mock_scenarios=tmp_path)])
        loader = ScenarioLoader()
        assert "pack_only" in {s.name for s in loader.list_scenarios()}
        assert loader.load_scenario("pack_only").description == "from the pack"

    def test_the_core_folder_wins_over_a_pack_of_the_same_name(self, tmp_path: Path) -> None:
        self._write(tmp_path, "demo_default", "a pack copy")
        NodeFactory.compose(packs=[SimpleNamespace(mock_templates={}, mock_scenarios=tmp_path)])
        assert ScenarioLoader().load_scenario("demo_default").description != "a pack copy"

    def test_a_product_without_the_pack_does_not_see_its_scenarios(self, tmp_path: Path) -> None:
        self._write(tmp_path, "pack_only", "from the pack")
        NodeFactory.compose(packs=[SimpleNamespace(mock_templates={}, mock_scenarios=tmp_path)])
        NodeFactory.compose(packs=[])
        loader = ScenarioLoader()
        assert "pack_only" not in {s.name for s in loader.list_scenarios()}
        with pytest.raises(FileNotFoundError):
            loader.load_scenario("pack_only")

    def test_a_reset_registry_names_no_pack_folder(self, tmp_path: Path) -> None:
        self._write(tmp_path, "pack_only", "from the pack")
        NodeFactory.compose(packs=[SimpleNamespace(mock_templates={}, mock_scenarios=tmp_path)])
        NodeFactory.reset_templates()
        with pytest.raises(FileNotFoundError):
            ScenarioLoader().load_scenario("pack_only")
