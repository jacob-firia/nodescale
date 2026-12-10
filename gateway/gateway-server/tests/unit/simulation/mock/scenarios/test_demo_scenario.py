# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The demo storyline scenario (demo.yaml).

``demo.yaml`` is the *shown* scenario for the demo product (where
``demo_default.yaml`` merely proves boot). These tests pin what the
storyline depends on:

* the scenario loads (``load_scenario`` runs ``validate_initial_observations``,
  which requires observed nodes to set ``tag_scanning: true`` explicitly in
  YAML — the template default is invisible to the loader);
* every node builds to a core kind under the demo composition
  (``NodeFactory.compose(packs=[])``);
* the seeded asset tags all sit above the -60 dBm gateway display threshold so
  they surface in ``/api/v1/asset-tags`` as "present";
* the scripted-alarm node (env-cold-a) keeps the cold-chain band the
  ``demo:alarm trip`` verb (set_env_reading to ~12.5 C) is written against.

The autouse ``_mock_template_registry`` fixture (tests/unit/simulation/conftest.py)
resets the process-global template registry around each test.
"""

from __future__ import annotations

import pytest

# Mirrors AssetTagSettings.gw_rssi_threshold_dbm — observations at or below
# this never surface in the asset-tags UI, which would silently hollow out the
# demo's "Asset Tags Present" card.
GW_RSSI_DISPLAY_THRESHOLD_DBM = -60.0


@pytest.mark.unit
class TestDemoScenario:
    """demo.yaml is a valid warehouse fleet with live tags."""

    def test_loads_and_validates(self) -> None:
        """The file parses AND passes initial-observation cross-validation."""
        from src.simulation.mock.scenarios.loader import ScenarioLoader

        config = ScenarioLoader().load_scenario("demo")
        assert config.name == "Demo"
        assert config.get_total_node_count() == 10

    def test_all_nodes_are_envsensor(self) -> None:
        """The whole fleet is the reference application's envsensor template."""
        from src.simulation.mock.scenarios.loader import ScenarioLoader

        config = ScenarioLoader().load_scenario("demo")
        assert {n.template for n in config.nodes} == {"envsensor"}

    async def test_nodes_build_under_demo_composition(self) -> None:
        """Every node constructs under compose(packs=[]), with no pack's templates."""
        from src.simulation.mock.scenarios.factory import NodeFactory
        from src.simulation.mock.scenarios.loader import ScenarioLoader

        config = ScenarioLoader().load_scenario("demo")
        NodeFactory.compose(packs=[])
        built = 0
        for node_config in config.nodes:
            for node in NodeFactory.create_nodes_from_config(node_config):
                assert node.node_type == "envsensor"
                built += 1
        assert built == 10

    def test_observed_nodes_declare_tag_scanning(self) -> None:
        """Nodes with initial_observations set tag_scanning explicitly.

        The loader's validate_initial_observations reads the YAML config, not
        the envsensor template default — an observed node without the explicit
        key fails scenario load, which under auto-start means a silent
        0-node MockNet.
        """
        from src.simulation.mock.scenarios.loader import ScenarioLoader

        config = ScenarioLoader().load_scenario("demo")
        by_id = {n.device_id: n for n in config.nodes}
        assert config.initial_observations, "storyline expects seeded tag observations"
        for device_id in config.initial_observations:
            assert (
                by_id[device_id].config.get("tag_scanning") is True
            ), f"{device_id} has observations but no explicit tag_scanning: true"

    def test_seeded_tags_are_above_display_threshold(self) -> None:
        """All six warehouse tags read as present: RSSI above the -60 dBm gate."""
        from src.simulation.mock.scenarios.loader import ScenarioLoader

        config = ScenarioLoader().load_scenario("demo")
        seeded_names = {obs.tag for observations in config.initial_observations.values() for obs in observations}
        world_names = {t.name for t in config.world_tags}
        assert len(config.world_tags) == 6
        assert seeded_names == world_names, "every world tag should be observed somewhere"
        for observations in config.initial_observations.values():
            for obs in observations:
                assert (
                    obs.rssi > GW_RSSI_DISPLAY_THRESHOLD_DBM
                ), f"tag '{obs.tag}' at {obs.rssi} dBm would be filtered by the gateway display threshold"

    def test_scripted_alarm_node_band(self) -> None:
        """env-cold-a keeps the cold-chain band the demo:alarm verb targets.

        The storyline trips at 12.5 C and clears at 3.6 C; both must stay on
        the right sides of temp_high (8.0) ± the envsensor hysteresis (2.0).
        """
        from src.simulation.mock.scenarios.loader import ScenarioLoader

        config = ScenarioLoader().load_scenario("demo")
        cold_a = next(n for n in config.nodes if n.device_id == "env-cold-a")
        temp_high = cold_a.config["temp_high"]
        assert temp_high == 8.0
        assert temp_high < 12.5, "trip setpoint must exceed the threshold"
        assert temp_high - 2.0 > 3.6, "clear setpoint must undercut threshold minus hysteresis"
        assert cold_a.config["air_temp"] < temp_high, "fleet must boot healthy"
