# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Feature-set keys are unique within the core and one pack.

A node reports its application's pack (``app.pack``), and the gateway
reads its other set keys in that pack's namespace beside the core's, so two
packs may use one key: an application written outside this repository needs no
global key, only one its own pack has not used. These tests build a model with
two test packs that share a key and check that one gateway decodes both, by
each node's pack, in the report, the twin and the ``featSets`` declaration.
"""

from __future__ import annotations

import pytest

from src.core.devices import feature_dialects
from src.mesh import codec, features_desc
from src.mesh.feature_encoder import FeatureSet, Fragment, PropAccess, PropDescriptor, PropType
from src.mesh.features_desc import NODE_SET


def _set(name: str, key: int, props: list[tuple[str, int, PropType]]) -> FeatureSet:
    return FeatureSet(
        name=name,
        key=key,
        description=f"test set {name}",
        properties=[
            PropDescriptor(pname, pkey, ptype, PropAccess.READ, description=pname) for pname, pkey, ptype in props
        ],
    )


# Two packs, one key, two schemas.
ALPHA = _set("alphaset", 200, [("level", 1, PropType.UINT32), ("note", 2, PropType.UINT8)])
BETA = _set("betaset", 200, [("temp", 1, PropType.FLOAT)])


def _two_pack_registry():
    fragments = [
        *features_desc.FRAGMENTS,
        Fragment(pack="alpha", feature_sets=[ALPHA]),
        Fragment(pack="beta", feature_sets=[BETA]),
    ]
    return features_desc._assemble(fragments)


@pytest.fixture
def two_packs(monkeypatch: pytest.MonkeyPatch):
    registry = _two_pack_registry()
    monkeypatch.setattr(codec, "get_registry", lambda: registry)
    monkeypatch.setattr(feature_dialects, "get_registry", lambda: registry)
    return registry


def _app_key() -> tuple[int, int]:
    app = features_desc.get_registry().features["app"]
    pack = app.get_prop_by_name("pack")
    assert pack is not None
    return app.key, pack.key


class TestRegistry:
    def test_two_packs_may_share_a_key(self) -> None:
        errors, _ = _two_pack_registry().validate()
        assert not errors

    def test_a_key_resolves_in_the_nodes_pack(self) -> None:
        reg = _two_pack_registry()
        assert reg.set_for_key(200, "alpha") is ALPHA
        assert reg.set_for_key(200, "beta") is BETA

    def test_a_shared_key_names_nothing_without_a_pack(self) -> None:
        reg = _two_pack_registry()
        assert reg.set_for_key(200) is None
        assert 200 not in reg.features_by_key

    def test_core_keys_resolve_in_every_pack(self) -> None:
        reg = _two_pack_registry()
        for pack in (None, "alpha", "beta", "unknown"):
            fs = reg.set_for_key(1, pack)
            assert fs is not None
            assert fs.name == NODE_SET

    def test_a_pack_this_gateway_lacks_finds_only_core_sets(self) -> None:
        assert _two_pack_registry().set_for_key(200, "gamma") is None

    def test_the_repositorys_keys_stay_readable_without_a_pack(self) -> None:
        reg = features_desc.get_registry()
        for pack in (None, "demo"):
            fs = reg.set_for_key(64, pack)
            assert fs is not None
            assert fs.name == "envsns"

    def test_an_application_set_without_a_position(self) -> None:
        reg = _two_pack_registry()
        assert not reg.has_position("alphaset")
        assert "alphaset" not in reg.feature_names_from_mask(0xFFFFFFFF)
        assert reg.schema_blob(ALPHA)[2] == reg.NO_POSITION

    @pytest.mark.parametrize(
        ("extra", "needle"),
        [
            (Fragment(pack="alpha", feature_sets=[_set("alpha2", 200, [("x", 1, PropType.UINT8)])]), "Duplicate"),
            (Fragment(pack="gamma", feature_sets=[_set("gammaset", 6, [("x", 1, PropType.UINT8)])]), "core's"),
            (Fragment(pack="gamma", feature_sets=[_set("alphaset", 201, [("x", 1, PropType.UINT8)])]), "name"),
        ],
    )
    def test_collisions_are_refused(self, extra: Fragment, needle: str) -> None:
        fragments = [
            *features_desc.FRAGMENTS,
            Fragment(pack="alpha", feature_sets=[ALPHA]),
            extra,
        ]
        errors, _ = features_desc._assemble(fragments).validate()
        assert any(needle in e for e in errors), errors


class TestDecode:
    def test_the_report_names_its_pack(self, two_packs) -> None:
        app_key, pack_key = _app_key()
        alpha = codec.decode_inbound_partial({app_key: {pack_key: "alpha"}, 200: {1: 7, 2: 3}})
        beta = codec.decode_inbound_partial({app_key: {pack_key: "beta"}, 200: {1: 21.5}})
        assert alpha.decoded["alphaset"] == {"level": 7, "note": 3}
        assert beta.decoded["betaset"] == {"temp": 21.5}
        assert not alpha.unknown_keys
        assert not beta.unknown_keys

    def test_the_twin_names_its_pack(self, two_packs) -> None:
        prior = {"app": {"pack": "beta"}}
        out = codec.decode_inbound_partial({200: {1: 19.0}}, prior_state=prior)
        assert out.decoded == {"betaset": {"temp": 19.0}}

    def test_no_pack_leaves_a_shared_key_unread(self, two_packs) -> None:
        out = codec.decode_inbound_partial({200: {1: 7}})
        assert "200" in out.unknown_keys
        assert not out.decoded

    def test_strict_decode_reads_the_pack_too(self, two_packs) -> None:
        app_key, pack_key = _app_key()
        out = codec.decode_inbound({app_key: {pack_key: "alpha"}, 200: {1: 9, 2: 1}})
        assert out["alphaset"] == {"level": 9, "note": 1}


class TestEncode:
    def test_a_write_goes_out_in_the_nodes_pack(self, two_packs) -> None:
        out = codec.encode_outbound({"alphaset": {"note": 1}}, prior_state={"app": {"pack": "alpha"}})
        assert out == {200: {2: 1}}

    def test_a_set_the_nodes_pack_does_not_name_is_held_back(self, two_packs) -> None:
        """The twin of a set the node left must not ride into another pack's set."""
        out = codec.encode_outbound(
            {"alphaset": {"note": 1}, "app": {"set": "x@1"}}, prior_state={"app": {"pack": "beta"}}
        )
        assert out == {13: {2: "x@1"}}

    def test_without_the_nodes_state_nothing_is_held_back(self, two_packs) -> None:
        assert codec.encode_outbound({"alphaset": {"note": 1}}) == {200: {2: 1}}

    def test_a_node_with_no_pack_takes_the_repositorys_keys(self) -> None:
        out = codec.encode_outbound({"envsns": {"sample_interval": 20}}, prior_state={})
        assert out == {64: {4: 20}}


class TestDeclaration:
    def test_featsets_resolve_in_the_nodes_pack(self, two_packs) -> None:
        node_props = {"featSets": [1, 6, 200, 0]}
        assert feature_dialects.declared_enabled_sets(node_props, "alpha") == {NODE_SET, "pwr", "alphaset"}
        assert feature_dialects.declared_enabled_sets(node_props, "beta") == {NODE_SET, "pwr", "betaset"}
        assert feature_dialects.declared_enabled_sets(node_props) == {NODE_SET, "pwr"}
