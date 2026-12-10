# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""cbor2's published advisories, each as the packet that exploits it, against the mesh decoders.

The mesh ports take CBOR from any host that reaches them, so each crafted
packet must be refused cleanly: no handler runs, nothing raises out of the
listener, and the gateway keeps going. The advisories, by GitHub id:

- GHSA-3c37-wwvx-h642 (CVE-2026-26209): deep nesting exhausts the stack. cbor2
  5.x raised RecursionError, which the decoders did not catch; 6.x stops at a
  nesting depth of 400 with CBORDecodeError.
- GHSA-55vx-2phh-7grr: chained shared references in a map key ran past the
  depth limit and crashed the process; 6.2.0 counts them against it.
- GHSA-wcj4-jw5j-44wh (CVE-2025-68131): a decoder reused across messages lent
  one message's shared values to the next. Every decode here uses a fresh one.
- GHSA-p6xp-9h6j-r278: map keys that all hash alike cost CPU quadratic in
  their number. cbor2 fixes it only by refusing non-string keys, which the
  mesh's integer-keyed maps need, so the listeners refuse a request larger
  than ``MAX_RPC_REQUEST_BYTES`` before decoding it.
"""

from __future__ import annotations

import asyncio
import io
import sys
from importlib.metadata import version
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiocoap
import cbor2
import pytest

from src.core.firmware.rules.bundle_rules import BundleError, _decode_header
from src.mesh.coap_rpc import CoAPRPC
from src.mesh.rpc_limits import MAX_RPC_REQUEST_BYTES
from src.mesh.udp6_rpc import UDP6RPC

pytestmark = pytest.mark.unit


def _shared_key_chain(links: int) -> bytes:
    chain = b"\x9f\xd8\x1c\x81\x00" + b"".join(b"\xd8\x1c\x81\xd8\x1d" + cbor2.dumps(i) for i in range(links)) + b"\xff"
    return b"\xa1" + chain + b"\x00"


def _colliding_map(keys: int) -> bytes:
    modulus = sys.hash_info.modulus
    first = (1 << 64) // modulus + 1
    body = b"".join(cbor2.dumps(i * modulus) + b"\x00" for i in range(first, first + keys))
    return b"\xb9" + keys.to_bytes(2, "big") + body


MALFORMED = {
    "deep nesting (CVE-2026-26209)": b"\x81" * 1000 + b"\x01",
    "very deep nesting": b"\x81" * 100_000 + b"\x01",
    "shared references in a map key (GHSA-55vx)": _shared_key_chain(500),
    "a shared reference to nothing (CVE-2025-68131)": bytes.fromhex("d81d00"),
    "a string longer than the packet": b"\x7b" + (2**62).to_bytes(8, "big"),
    "a string that is not UTF-8": b"\x62\xff\xfe",
    "a truncated array": b"\x83\x01",
}
OVERSIZED = _colliding_map(5000)


def test_cbor2_is_past_every_advisory() -> None:
    major, minor = (int(part) for part in version("cbor2").split(".")[:2])
    assert (major, minor) >= (6, 2)


@pytest.mark.parametrize("packet", MALFORMED.values(), ids=MALFORMED.keys())
def test_each_crafted_packet_is_a_decode_error(packet: bytes) -> None:
    with pytest.raises(cbor2.CBORError):
        cbor2.loads(packet)


def test_one_message_s_shared_values_never_reach_the_next() -> None:
    cbor2.loads(cbor2.dumps(cbor2.CBORTag(28, "secret")))
    with pytest.raises(cbor2.CBORDecodeError, match="shared reference"):
        cbor2.loads(bytes.fromhex("d81d00"))


def test_a_colliding_map_is_larger_than_any_request_decoded() -> None:
    assert len(OVERSIZED) > MAX_RPC_REQUEST_BYTES
    # What fits in the cap holds too few keys to cost anything.
    assert len(_colliding_map(MAX_RPC_REQUEST_BYTES // 12)) <= MAX_RPC_REQUEST_BYTES + 12


# ── The registration listener (UDP 2113) ───────────────────────────────


async def _udp_receive(packet: bytes) -> AsyncMock:
    rpc = UDP6RPC()
    handler = AsyncMock()
    rpc.register_handler("register", handler)
    protocol = UDP6RPC._UDP6ServerProtocol(rpc)
    protocol.datagram_received(packet, ("fd12:3456::7", 2113, 0, 0))
    await asyncio.gather(*list(protocol._background_tasks))
    return handler


@pytest.mark.parametrize("packet", [*MALFORMED.values(), OVERSIZED], ids=[*MALFORMED.keys(), "colliding keys"])
async def test_the_registration_listener_drops_each_crafted_packet(packet: bytes) -> None:
    handler = await _udp_receive(packet)
    handler.assert_not_awaited()


async def test_an_oversized_datagram_is_not_decoded(monkeypatch: pytest.MonkeyPatch) -> None:
    loads = MagicMock(side_effect=AssertionError("decoded"))
    monkeypatch.setattr("src.mesh.udp6_rpc.cbor2.loads", loads)
    await _udp_receive(OVERSIZED)
    loads.assert_not_called()


async def test_a_registration_still_reaches_its_handler() -> None:
    handler = await _udp_receive(cbor2.dumps(["register", ["0011223344556677"]]))
    handler.assert_awaited_once()


# ── The CoAP RPC resource (5683) ───────────────────────────────────────


async def _coap_post(packet: bytes) -> tuple[aiocoap.Message, AsyncMock]:
    handler = AsyncMock(return_value=None)
    site = CoAPRPC._RpcResource({"fget": handler})
    request: Any = MagicMock(payload=packet)
    request.remote.uri = "coap://[fd12:3456::7]"
    return await site.render_post(request), handler


@pytest.mark.parametrize("packet", MALFORMED.values(), ids=MALFORMED.keys())
async def test_the_coap_resource_refuses_each_crafted_packet(packet: bytes) -> None:
    reply, handler = await _coap_post(packet)
    # 4.13 unread when over the cap, else 4.00 once decoding fails.
    expected = aiocoap.REQUEST_ENTITY_TOO_LARGE if len(packet) > MAX_RPC_REQUEST_BYTES else aiocoap.BAD_REQUEST
    assert reply.code == expected
    handler.assert_not_awaited()


async def test_the_coap_resource_answers_an_oversized_request_4_13(monkeypatch: pytest.MonkeyPatch) -> None:
    loads = MagicMock(side_effect=AssertionError("decoded"))
    monkeypatch.setattr("src.mesh.coap_rpc.cbor2.loads", loads)
    reply, handler = await _coap_post(OVERSIZED)
    assert reply.code == aiocoap.REQUEST_ENTITY_TOO_LARGE
    loads.assert_not_called()
    handler.assert_not_awaited()


async def test_a_request_within_the_cap_still_runs() -> None:
    reply, handler = await _coap_post(cbor2.dumps(["fget", [1]]))
    assert reply.code == aiocoap.CHANGED
    handler.assert_awaited_once()


# ── A bundle's header ──────────────────────────────────────────────────


@pytest.mark.parametrize("packet", MALFORMED.values(), ids=MALFORMED.keys())
def test_a_crafted_bundle_header_is_a_bundle_error(packet: bytes) -> None:
    with pytest.raises(BundleError, match="not CBOR"):
        _decode_header(packet)


def test_a_bundle_header_decodes_with_a_fresh_decoder() -> None:
    assert cbor2.CBORDecoder(io.BytesIO(cbor2.dumps({"app": "x"}))).decode() == {"app": "x"}
    assert _decode_header(cbor2.dumps({"app": "x"})) == {"app": "x"}
