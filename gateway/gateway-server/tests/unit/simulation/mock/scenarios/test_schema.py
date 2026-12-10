# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

import pytest

from src.simulation.mock.scenarios.schema import (
    ScenarioConfig,
    ScenarioNodeConfig,
    TagObservationConfig,
    WorldTagConfig,
    get_valid_templates,
)


@pytest.mark.unit
class TestWorldTagConfig:
    def test_int_mac_passes_through(self) -> None:
        cfg = WorldTagConfig(mac=0xABC)
        assert cfg.mac == 0xABC

    def test_hex_string_mac_normalizes_to_int(self) -> None:
        # model_validate is the Pydantic v2 idiom for validating raw input
        # (YAML-loaded dicts); __init__ is for already-typed values.
        cfg = WorldTagConfig.model_validate({"mac": "0xABC"})
        assert cfg.mac == 0xABC

    def test_decimal_string_mac_normalizes_to_int(self) -> None:
        cfg = WorldTagConfig.model_validate({"mac": "2748"})
        assert cfg.mac == 2748

    def test_negative_mac_raises(self) -> None:
        with pytest.raises(ValueError, match="non-negative"):
            WorldTagConfig(mac=-1)

    def test_mac_above_48_bits_raises(self) -> None:
        with pytest.raises(ValueError, match="48 bits"):
            WorldTagConfig(mac=1 << 48)

    def test_max_48_bit_mac_round_trips(self) -> None:
        # Pin the upper boundary so a future "off-by-one tightening" can't
        # silently reject the largest valid MAC.
        cfg = WorldTagConfig(mac=(1 << 48) - 1)
        assert cfg.mac == (1 << 48) - 1

    def test_bool_mac_rejected(self) -> None:
        # bool is an int subclass in Python; without the explicit reject,
        # YAML `mac: true` would silently coerce to mac=1.
        with pytest.raises(TypeError, match="bool"):
            WorldTagConfig.model_validate({"mac": True})

    def test_name_optional(self) -> None:
        cfg = WorldTagConfig(mac=0xABC)
        assert cfg.name is None


@pytest.mark.unit
class TestTagObservationConfig:
    def test_string_tag_kept_as_string(self) -> None:
        cfg = TagObservationConfig(tag="welder", rssi=-65.0)
        assert cfg.tag == "welder"

    def test_int_tag_kept_as_int(self) -> None:
        cfg = TagObservationConfig(tag=0xABC, rssi=-65.0)
        assert cfg.tag == 0xABC

    def test_bool_tag_rejected(self) -> None:
        # Same hazard as WorldTagConfig.mac: YAML `tag: true` would otherwise
        # silently coerce to MAC 0x1 and auto-register an unintended
        # observation, since the loader treats an int tag as a MAC.
        with pytest.raises(TypeError, match="bool"):
            TagObservationConfig.model_validate({"tag": True, "rssi": -65.0})


@pytest.mark.unit
class TestNodeConfigIdPatternUniqueness:
    def test_count_one_without_placeholder_allowed(self) -> None:
        # count=1 doesn't need {i} since there's only one node.
        cfg = ScenarioNodeConfig(template="envsensor", count=1, id_pattern="sensor-1", config={})
        assert cfg.id_pattern == "sensor-1"

    def test_explicit_node_id_with_count_one_overrides_pattern_check(self) -> None:
        cfg = ScenarioNodeConfig(
            template="envsensor",
            count=1,
            device_id="explicit-name",
            id_pattern="ignored",
            config={},
        )
        assert cfg.device_id == "explicit-name"

    def test_count_gt_one_without_placeholder_rejected(self) -> None:
        with pytest.raises(ValueError, match=r"\{i\}.*placeholder"):
            ScenarioNodeConfig(template="envsensor", count=2, id_pattern="sensor-static", config={})

    def test_count_gt_one_with_simple_placeholder_allowed(self) -> None:
        cfg = ScenarioNodeConfig(template="envsensor", count=3, id_pattern="sensor-{i}", config={})
        assert cfg.count == 3

    def test_count_gt_one_with_format_spec_placeholder_allowed(self) -> None:
        # {i:02d} is the production form used by builtin scenarios.
        cfg = ScenarioNodeConfig(template="envsensor", count=5, id_pattern="env_{i:02d}", config={})
        assert cfg.count == 5


@pytest.mark.unit
class TestScenarioConfigTagFields:
    def _minimal_scenario(self, **extras) -> dict:
        return {
            "name": "t",
            "nodes": [],
            **extras,
        }

    def test_world_tags_default_empty(self) -> None:
        cfg = ScenarioConfig(**self._minimal_scenario())
        assert cfg.world_tags == []

    def test_initial_observations_default_empty(self) -> None:
        cfg = ScenarioConfig(**self._minimal_scenario())
        assert cfg.initial_observations == {}

    def test_world_tags_parses_list(self) -> None:
        cfg = ScenarioConfig(
            **self._minimal_scenario(
                world_tags=[{"name": "welder", "mac": "0xABC"}],
            )
        )
        assert cfg.world_tags[0].mac == 0xABC
        assert cfg.world_tags[0].name == "welder"

    def test_initial_observations_parses_dict(self) -> None:
        cfg = ScenarioConfig(
            **self._minimal_scenario(
                initial_observations={
                    "sensor-1": [{"tag": "welder", "rssi": -65.0}],
                },
            )
        )
        assert cfg.initial_observations["sensor-1"][0].tag == "welder"
        assert cfg.initial_observations["sensor-1"][0].rssi == -65.0

    def test_duplicate_world_tag_mac_rejected(self) -> None:
        with pytest.raises(ValueError, match="duplicate"):
            ScenarioConfig(
                **self._minimal_scenario(
                    world_tags=[
                        {"mac": 0xABC, "name": "a"},
                        {"mac": 0xABC, "name": "b"},
                    ],
                )
            )

    def test_duplicate_world_tag_name_rejected(self) -> None:
        with pytest.raises(ValueError, match="duplicate"):
            ScenarioConfig(
                **self._minimal_scenario(
                    world_tags=[
                        {"mac": 0xABC, "name": "welder"},
                        {"mac": 0xDEF, "name": "welder"},
                    ],
                )
            )

    def test_commission_observers_defaults_false(self) -> None:
        # Default-off keeps existing scenarios (especially demo_default) free
        # of side effects on the gateway-side NodeConfig store. Demo
        # scenarios opt in explicitly.
        cfg = ScenarioConfig(**self._minimal_scenario())
        assert cfg.commission_observers is False

    def test_commission_observers_round_trips_true(self) -> None:
        cfg = ScenarioConfig(**self._minimal_scenario(commission_observers=True))
        assert cfg.commission_observers is True


@pytest.mark.unit
class TestFlapAfterNTemplateRegistration:
    def test_flap_after_n_is_a_valid_template(self) -> None:
        # get_valid_templates now delegates to the runtime registry (the one
        # source of truth); flap_after_n is a core template so it is present
        # whenever the core baseline is registered.
        assert "flap_after_n" in get_valid_templates()

    def test_flap_after_n_maps_to_node_class(self) -> None:
        # The registry maps the flap_after_n name to FlapAfterNNode (was the
        # hand-synced NODE_TEMPLATES["flap_after_n"] == "FlapAfterNNode" string).
        from src.simulation.mock.nodes.connectivity import FlapAfterNNode
        from src.simulation.mock.scenarios.factory import NodeFactory

        node = NodeFactory.create_node(device_id="flap-map", template="flap_after_n", config={})
        assert isinstance(node, FlapAfterNNode)

    def test_deaf_after_n_is_a_valid_template(self) -> None:
        from src.simulation.mock.nodes.connectivity import DeafAfterNNode
        from src.simulation.mock.scenarios.factory import NodeFactory

        assert "deaf_after_n" in get_valid_templates()
        node = NodeFactory.create_node(device_id="deaf-map", template="deaf_after_n", config={})
        assert isinstance(node, DeafAfterNNode)

    def test_node_config_accepts_flap_after_n_template(self) -> None:
        cfg = ScenarioNodeConfig(
            device_id="flap-1",
            template="flap_after_n",
            config={"responses_before_drop": 4},
        )
        assert cfg.template == "flap_after_n"
        assert cfg.config["responses_before_drop"] == 4
