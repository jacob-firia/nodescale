# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""gbl.py, the independent GBL check, on the committed vectors: no Commander needed.

    uv run --no-project --with pytest==8.4.2 --with cryptography==44.0.0 \
        python -m pytest -q firmware/python/tests/test_gbl_oracle.py

The vectors (tests/vectors/gbl/, made by make_vectors.sh) were signed by the vendor's
Commander, with its own signing, not by sign.py, so the oracle is checked against a third program.
"""

import os
import struct
import sys
import zlib

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
VECTORS = os.path.join(HERE, "vectors", "gbl")
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))

import gbl  # noqa: E402


def _read(name):
    with open(os.path.join(VECTORS, name), "rb") as f:
        return f.read()


@pytest.fixture(scope="module")
def key():
    return gbl.load_public_key(_read("test-key.pub.pem"))


@pytest.fixture(scope="module")
def signed():
    return _read("signed.gbl")


def _recrc(data):
    """`data` with its end tag's CRC made right again, as an attacker who edits the file can."""
    g = gbl.split(data)
    end = g.tags[-1].offset
    return data[: end + 8] + struct.pack("<I", zlib.crc32(data[: end + 8])) + data[end + 12 :]


def test_accepts_a_signed_gbl(key, signed):
    g = gbl.verify(signed, key)
    assert g.signed
    assert [t.tag_id for t in g.tags][-2:] == [gbl.TAG_SIGNATURE, gbl.TAG_END]


def test_a_private_key_pem_gives_its_public_key(key):
    assert gbl.load_public_key(_read("test-key.pem")).public_numbers() == key.public_numbers()


@pytest.mark.parametrize("where", ["header", "program", "signature"])
def test_rejects_one_flipped_byte(key, signed, where):
    g = gbl.parse(signed)
    tag = {"header": g.tags[0], "program": g.find(gbl.TAG_PROG_LZMA), "signature": g.find(gbl.TAG_SIGNATURE)}[where]
    at = tag.offset + 8 + len(tag.data) // 2
    data = bytearray(signed)
    data[at] ^= 0x01
    with pytest.raises(gbl.GblError, match="CRC"):
        gbl.verify(bytes(data), key)
    # With the CRC made right again, the signature still catches it.
    with pytest.raises(gbl.GblError):
        gbl.verify(_recrc(bytes(data)), key)


def test_rejects_a_flipped_program_byte_even_with_a_fixed_crc(key, signed):
    g = gbl.parse(signed)
    prog = g.find(gbl.TAG_PROG_LZMA)
    data = bytearray(signed)
    data[prog.offset + 8 + len(prog.data) - 3] ^= 0x80
    with pytest.raises(gbl.GblError, match="GBL signature does not verify"):
        gbl.verify(_recrc(bytes(data)), key)


def test_rejects_another_key(key):
    with pytest.raises(gbl.GblError, match="GBL signature does not verify"):
        gbl.verify(_read("wrong-key.gbl"), key)


def test_rejects_a_core_signed_by_another_key(key):
    # The GBL's signature is good; the core inside it would not start.
    data = _read("core-wrong-key.gbl")
    gbl.verify(data, key, secure_boot=False)
    with pytest.raises(gbl.GblError, match="secure boot signature does not verify"):
        gbl.verify(data, key)


def test_rejects_a_core_not_signed_for_secure_boot(key):
    data = _read("core-unsigned.gbl")
    gbl.verify(data, key, secure_boot=False)
    with pytest.raises(gbl.GblError, match="not signed for secure boot"):
        gbl.verify(data, key)


def test_rejects_unsigned(key):
    with pytest.raises(gbl.GblError, match="unsigned"):
        gbl.verify(_read("unsigned.gbl"), key)


@pytest.mark.parametrize("cut", [1, 4, 12, 80, 400])
def test_rejects_truncated(key, signed, cut):
    end = gbl.split(signed).tags[-1].offset + 12  # the CRC's last byte; padding follows
    with pytest.raises(gbl.GblError, match="truncated"):
        gbl.verify(signed[: end - cut], key)


def test_padding_may_be_cut(key, signed):
    end = gbl.split(signed).tags[-1].offset + 12
    gbl.verify(signed[:end], key)


def test_rejects_the_signature_moved_off_the_end(key, signed):
    # Strip the end tag and padding, then re-append a copy of the signature tag.
    g = gbl.parse(signed)
    sig = g.find(gbl.TAG_SIGNATURE)
    end = g.tags[-1].offset
    body = signed[:end] + signed[sig.offset : sig.offset + 72]
    body += struct.pack("<II", gbl.TAG_END, 4)
    body += struct.pack("<I", zlib.crc32(body))
    with pytest.raises(gbl.GblError, match="more than one signature"):
        gbl.verify(body, key)


def test_rejects_bytes_after_the_end_tag(key, signed):
    with pytest.raises(gbl.GblError, match="not 0xFF padding"):
        gbl.verify(signed + b"\x00", key)
    gbl.verify(signed + b"\xff" * 3, key)


def test_rejects_a_file_that_is_not_a_gbl(key):
    data = struct.pack("<II", gbl.TAG_END, 4)
    data += struct.pack("<I", zlib.crc32(data))
    with pytest.raises(gbl.GblError, match="not a GBL"):
        gbl.verify(data, key)


def test_cli(signed, tmp_path, capsys):
    path = tmp_path / "x.gbl"
    path.write_bytes(signed)
    pub = os.path.join(VECTORS, "test-key.pub.pem")
    assert gbl.main(["verify", str(path), "--key", pub]) == 0
    path.write_bytes(signed[:-8])
    assert gbl.main(["verify", str(path), "--key", pub]) == 1
    assert "truncated" in capsys.readouterr().err
    assert gbl.main(["info", os.path.join(VECTORS, "signed.gbl")]) == 0
    assert "signature" in capsys.readouterr().out
