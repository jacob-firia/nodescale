# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""thrdnet: a Thread node's own report of where it sits in the mesh.

The set belongs to the OpenThread network adapter, so it is core (key 12, the
first free core key) and opt-in: only an image that names it carries it. An
image built from the whole model must not change for it, so the whole-model
image, and the features.{c,h} it generates, leave it out while the gateway's
registry decodes it.
"""

from __future__ import annotations

from src.mesh import features_desc
from src.mesh.feature_codegen import FeatureCodegen
from src.mesh.features_desc import NODE_SET, build_image_registry

KEYS = {
    "rloc16": 1,
    "extAddr": 2,
    "role": 3,
    "upRloc16": 4,
    "upExtAddr": 5,
    "pathCost": 6,
    "upRssi": 7,
    "upMargin": 8,
    "brRloc16": 9,
}


def _thrdnet():
    return next(fs for fs in features_desc.get_registry().feature_sets if fs.name == "thrdnet")


def test_it_is_a_core_opt_in_set_at_key_12_bit_11() -> None:
    fs = _thrdnet()
    assert (fs.key, fs.opt_in, fs.always_on) == (12, True, False)
    assert features_desc.FEATURE_SET_POSITIONS["thrdnet"] == 11
    core = next(f for f in features_desc.FRAGMENTS if f.pack == "core")
    assert fs in core.feature_sets


def test_its_keys() -> None:
    assert {p.name: p.key for p in _thrdnet().properties} == KEYS


def test_every_property_starts_at_its_no_reading_sentinel() -> None:
    init = {p.name: p.init_value for p in _thrdnet().properties}
    assert init["rloc16"] == init["upRloc16"] == init["brRloc16"] == 0xFFFE
    assert init["pathCost"] == init["upMargin"] == 255
    assert init["upRssi"] == -255  # the same "no reading" as node.meshRssi


def test_the_whole_model_image_leaves_it_out() -> None:
    whole = build_image_registry()
    assert "thrdnet" not in {fs.name for fs in whole.feature_sets}
    assert "thread_envnode" not in {r.name for r in whole.roles}
    assert "thrdnet" not in FeatureCodegen(whole).generate_header().lower()
    assert "thrdnet" not in FeatureCodegen(whole).generate_source().lower()


def test_the_thread_sensor_image_carries_it() -> None:
    reg = build_image_registry(role="thread_envnode", nv_layout="extended")
    assert [fs.name for fs in reg.feature_sets] == [NODE_SET, "pwr", "envsns", "thrdnet"]
    assert reg.feature_bit("thrdnet") == 1 << 11
    header = FeatureCodegen(reg).generate_header()
    assert "thrdnet_properties_t* features_get_thrdnet(void);" in header
    assert "THRDNET_ROLE_ROUTER = 3" in header


def test_a_node_report_decodes_on_the_gateway() -> None:
    wire = {12: {1: 0x6C00, 3: 3, 4: 0x3000, 6: 2, 7: -61, 8: 38}}
    decoded = features_desc.decode_message(wire)
    assert decoded == {
        "thrdnet": {"rloc16": 0x6C00, "role": 3, "upRloc16": 0x3000, "pathCost": 2, "upRssi": -61, "upMargin": 38}
    }
