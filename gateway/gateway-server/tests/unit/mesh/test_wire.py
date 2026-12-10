# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's wire constants (``src/mesh/wire.py``) are the node firmware's."""

import re
from pathlib import Path

import pytest

from src.mesh import wire

pytestmark = pytest.mark.unit

CORE = Path(__file__).resolve().parents[5] / "firmware" / "core"


def _define(header: str, name: str) -> int:
    text = (CORE / header).read_text()
    match = re.search(rf"^#define\s+{name}\s+(\d+)", text, re.MULTILINE)
    assert match, f"{header} defines no {name}"
    return int(match.group(1))


def test_the_ports_are_the_firmware_s() -> None:
    assert _define("node_proto.h", "NODE_PROTO_ADVERTISE_PORT") == wire.ADVERTISE_PORT
    assert _define("node_proto.h", "NODE_PROTO_REGISTER_PORT") == wire.REGISTER_PORT
    assert _define("coap_server.h", "COAP_SERVER_PORT") == wire.COAP_PORT
    assert _define("ota/mfota_rx.h", "MFOTA_UDP_PORT") == wire.MFOTA_PORT


def test_the_group_is_realm_local_all_nodes() -> None:
    assert wire.ALL_NODES == "ff03::1"
