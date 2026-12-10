# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A property whose spec hints give it the ``mac48`` kind decodes as MAC text, compiled or learned."""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.core.firmware.rules.bundle_schemas import parse_schema_v1
from src.mesh import features_desc, spec_v1
from src.mesh.codec import decode_inbound, decode_inbound_partial
from src.mesh.compiled_specs import compiled_set_hints
from src.mesh.feature_encoder import PropType
from src.mesh.learned_sets import NodeSchema
from tests.fixtures.app_schemas import renamed

pytestmark = pytest.mark.unit

FULL = features_desc.get_registry()
TAGCTL = FULL.features["tagctl"]
TAG_MAC = next(p for p in TAGCTL.properties if p.name == "tag_mac")


def test_the_spec_format_takes_the_mac48_kind() -> None:
    doc = {"v": 1, "sets": {"s": {"props": {"1": {"kind": "mac48"}}}}}
    assert spec_v1.check(doc, {"s": {1: False}}) == doc


def test_the_core_spec_gives_the_tag_mac_the_mac48_kind() -> None:
    assert TAG_MAC.prop_type == PropType.UINT64_ARRAY
    assert compiled_set_hints()["tagctl"]["props"][str(TAG_MAC.key)]["kind"] == "mac48"


def test_a_compiled_mac48_property_decodes_as_text() -> None:
    got = decode_inbound({TAGCTL.key: {TAG_MAC.key: [0x1234_AABBCCDDEEFF, 0x112233445566, 0]}})
    assert got == {"tagctl": {"tag_mac": ["aa:bb:cc:dd:ee:ff", "11:22:33:44:55:66", "00:00:00:00:00:00"]}}
    assert decode_inbound({TAGCTL.key: {TAG_MAC.key: None}}) == {"tagctl": {"tag_mac": None}}


@pytest.mark.parametrize(
    ("hints", "expected"),
    [
        ({"props": {str(TAG_MAC.key): {"kind": "mac48"}}}, ["aa:bb:cc:dd:ee:ff"]),
        ({}, [0xAABBCCDDEEFF]),
    ],
)
def test_a_learned_set_reads_mac48_from_its_own_hints(hints: dict, expected: list) -> None:
    learned = parse_schema_v1(renamed(bytes(FULL.schema_blob(TAGCTL)), "mytags", key=71))
    node = NodeSchema("myapp", {71: replace(learned, hints=hints)})
    got = decode_inbound_partial({71: {TAG_MAC.key: [0xAABBCCDDEEFF]}}, schema=node)
    assert got.decoded["mytags"]["tag_mac"][:1] == expected
