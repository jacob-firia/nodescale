# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The multicast FOTA reference encoder: header layout, fragmenting and XOR parity.

The firmware decoder is host-tested against this module (the SIL tier); these
tests pin the encoder itself so a change here is a deliberate wire change.
"""

from __future__ import annotations

import os
import struct
import zlib

import pytest

from src.core.firmware.rules.multicast_pacing import TUNNEL_FRAG_SIZE
from src.core.mfota.rules.fragments import (
    HDR_LEN,
    KIND_DATA,
    KIND_XOR,
    MAX_FRAG_SIZE,
    MAX_FRAGS,
    PARITY_STRIDES,
    Image,
    min_frag_size,
    parse_header,
)
from src.core.mfota.rules.pacing import frag_size_for

# The node's main-processor image byte, as its table gives it.
TARGET_MAIN = 1


def _image(size: int, frag_size: int = 100) -> Image:
    return Image(target=TARGET_MAIN, version=7.1, data=os.urandom(size), frag_size=frag_size)


def test_header_is_21_bytes_network_order() -> None:
    img = _image(250)
    dg = img.data_datagram(2)
    assert len(dg) == HDR_LEN + 50  # last fragment trimmed
    assert dg[0] == ord("F")
    assert dg[1] == (1 << 4) | KIND_DATA
    assert dg[2] == TARGET_MAIN
    assert struct.unpack(">f", dg[3:7])[0] == pytest.approx(7.1)
    assert struct.unpack(">I", dg[7:11])[0] == zlib.crc32(img.data)
    assert struct.unpack(">I", dg[11:15])[0] == 250
    assert struct.unpack(">HHH", dg[15:21]) == (100, 2, 0)
    hdr = parse_header(dg)
    assert (hdr.kind, hdr.index, hdr.stride, hdr.frag_size, hdr.image_size) == (KIND_DATA, 2, 0, 100, 250)


def test_fragment_count_and_last_fragment_trim() -> None:
    img = _image(1000, 400)
    assert img.frag_count == 3
    assert [len(img.fragment(i)) for i in range(3)] == [400, 400, 200]
    assert b"".join(img.fragment(i) for i in range(3)) == img.data
    exact = _image(800, 400)
    assert exact.frag_count == 2
    assert len(exact.fragment(1)) == 400


def test_parity_is_xor_of_padded_group_members() -> None:
    img = _image(1000, 400)  # K = 3
    p = img.parity(2, 0)  # fragments 0 and 2; 2 is the trimmed one
    expect = bytes(a ^ b for a, b in zip(img.fragment(0), img.fragment(2) + bytes(200), strict=True))
    assert p == expect
    assert len(p) == 400
    dg = img.parity_datagram(2, 0)
    hdr = parse_header(dg)
    assert (hdr.kind, hdr.index, hdr.stride) == (KIND_XOR, 0, 2)
    assert dg[HDR_LEN:] == p


def test_stride_one_parity_repairs_any_single_hole() -> None:
    img = _image(2000, 256)
    whole = img.parity(1, 0)
    for missing in range(img.frag_count):
        acc = bytearray(whole)
        for i in range(img.frag_count):
            if i != missing:
                frag = img.padded_fragment(i)
                for b in range(256):
                    acc[b] ^= frag[b]
        assert bytes(acc)[: len(img.fragment(missing))] == img.fragment(missing)


def test_parity_tail_covers_every_offset_and_skips_oversize_strides() -> None:
    img = _image(2000, 100)  # K = 20
    kinds = [parse_header(dg) for dg in img.parity_tail()]
    strides = sorted({h.stride for h in kinds}, reverse=True)
    assert strides == [s for s in PARITY_STRIDES if s <= 20]
    for s in strides:
        assert sorted(h.index for h in kinds if h.stride == s) == list(range(s))
    big = _image(452_616, TUNNEL_FRAG_SIZE)
    assert sum(1 for _ in big.parity_tail()) == sum(PARITY_STRIDES) == 150


def test_campaign_pass_is_data_then_parity() -> None:
    img = _image(1000, 400)
    dgs = list(img.campaign_pass())
    assert [parse_header(d).kind for d in dgs[:3]] == [KIND_DATA] * 3
    assert all(parse_header(d).kind == KIND_XOR for d in dgs[3:])
    assert list(img.campaign_pass(parity=False)) == dgs[:3]


def test_frag_size_must_be_a_flash_word_multiple_within_the_ceiling() -> None:
    for bad in (0, 2, 1211, MAX_FRAG_SIZE + 4):
        with pytest.raises(ValueError, match="frag_size"):
            _image(100, bad)
    assert TUNNEL_FRAG_SIZE % 4 == 0
    assert TUNNEL_FRAG_SIZE <= MAX_FRAG_SIZE
    assert _image(452_616, TUNNEL_FRAG_SIZE).frag_count == 396


def test_an_image_holds_at_most_the_receivers_fragments() -> None:
    """The receiver's bitmap is MAX_FRAGS bits; an image over it would never complete."""
    assert _image(MAX_FRAGS * 100, 100).frag_count == MAX_FRAGS
    with pytest.raises(ValueError, match="over the receiver's 1024; use at least 104"):
        _image(MAX_FRAGS * 100 + 1, 100)
    assert min_frag_size(MAX_FRAGS * 100 + 1) == 104
    assert min_frag_size(10) == 4


def test_each_technology_has_its_fragment_unless_the_image_needs_larger() -> None:
    assert frag_size_for("wisun", 486_612) == 640
    assert frag_size_for("thread", 486_612) == 640
    assert frag_size_for("thread", 700_000) == 684  # 1024 fragments of 684
    assert frag_size_for("thread", 640 * MAX_FRAGS) == 640


def test_parse_header_rejects_foreign_datagrams() -> None:
    with pytest.raises(ValueError, match="not a multicast FOTA datagram"):
        parse_header(b"\x00" * 30)
    with pytest.raises(ValueError, match="short datagram"):
        parse_header(b"F" * 10)


@pytest.mark.parametrize("parity", [True, False])
def test_pass_datagram_is_random_access_into_campaign_pass(parity: bool) -> None:
    img = _image(3 * 1000 + 7, frag_size=100)
    whole = list(img.campaign_pass(parity=parity))
    assert img.pass_length(parity=parity) == len(whole)
    assert [img.pass_datagram(n, parity=parity) for n in range(len(whole))] == whole
    with pytest.raises(IndexError):
        img.pass_datagram(len(whole), parity=parity)
