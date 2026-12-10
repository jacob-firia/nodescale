# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The optional core sets: an image may leave out tagctl and thrdnet.

An image names the optional sets it compiles (the firmware's
cmake/optional_sets.cmake); one that leaves a set out generates none of its C
and its nodes never report it. Nothing on the wire moves: the gateway's
registry holds both sets at their keys whatever an image compiles, so a node
that carries one decodes as before and a node that carries neither decodes
too.
"""

from __future__ import annotations

from src.mesh import features_core, features_desc
from src.mesh.feature_codegen import FeatureCodegen
from src.mesh.features_desc import NODE_SET, build_image_registry

WP2_CORE = [NODE_SET, "pwr", "app"]


def _set(name: str):
    return next(fs for fs in features_desc.get_registry().feature_sets if fs.name == name)


def test_the_optional_sets_are_opt_in_core_sets_at_their_keys() -> None:
    assert features_core.OPTIONAL_SETS == ("tagctl", "thrdnet")
    core = next(f for f in features_desc.FRAGMENTS if f.pack == "core")
    for name, key in (("tagctl", 9), ("thrdnet", 12)):
        fs = _set(name)
        assert fs in core.feature_sets
        assert (fs.key, fs.opt_in, fs.always_on) == (key, True, False)


def test_the_whole_model_image_carries_neither() -> None:
    names = {fs.name for fs in build_image_registry().feature_sets}
    assert names.isdisjoint(features_core.OPTIONAL_SETS)
    assert {NODE_SET, "pwr"} <= names


def test_an_image_without_them_generates_none_of_their_c() -> None:
    codegen = FeatureCodegen(build_image_registry(sets=WP2_CORE, nv_layout="extended", runtime_sets=True))
    header, source = codegen.generate_header(), codegen.generate_source()
    for name in features_core.OPTIONAL_SETS:
        assert f"FEATURE_{name.upper()}_ENABLED" not in header
        assert f"features_get_{name}" not in header + source
    assert "FEATURE_APP_ENABLED" in header


def test_naming_them_adds_only_their_own_c() -> None:
    """The node core's default (thrdnet) is its sets without the option plus thrdnet's own."""
    without = build_image_registry(sets=WP2_CORE, nv_layout="extended", runtime_sets=True)
    default = build_image_registry(sets=[*WP2_CORE, "thrdnet"], nv_layout="extended", runtime_sets=True)
    assert [fs.name for fs in default.feature_sets] == [NODE_SET, "pwr", "thrdnet", "app"]
    assert default.feature_bit("thrdnet") == 1 << 11
    assert default.feature_bit("app") == without.feature_bit("app")


def test_order_in_the_set_list_does_not_change_the_image() -> None:
    a = FeatureCodegen(
        build_image_registry(sets=[NODE_SET, "pwr", "thrdnet", "app"], nv_layout="extended", runtime_sets=True)
    )
    b = FeatureCodegen(
        build_image_registry(sets=[NODE_SET, "pwr", "app", "thrdnet"], nv_layout="extended", runtime_sets=True)
    )
    assert a.generate_header() == b.generate_header()
    assert a.generate_source() == b.generate_source()


def test_a_report_without_them_decodes_and_one_with_them_still_does() -> None:
    assert features_desc.decode_message({1: {5: -70}}) == {NODE_SET: {"meshRssi": -70}}
    assert features_desc.decode_message({9: {1: True}, 12: {3: 2}}) == {
        "tagctl": {"scan_en": True},
        "thrdnet": {"role": 2},
    }
