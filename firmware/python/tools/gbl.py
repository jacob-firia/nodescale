#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""gbl.py: an independent check of a signed GBL, the way the node's bootloader checks it.

    gbl.py verify <file.gbl> --key <public.pem> [--no-secure-boot]
    gbl.py info <file.gbl>

A GBL (Gecko Bootloader file, format version 3) is a run of tags, each a little-endian tag id
and length followed by that many bytes. The bootloader that enforces signed upgrades accepts a
GBL only when:

- the header tag comes first and names format version 3, with the signature bit set in its type;
- an ECDSA P-256 signature tag holds r and s (32 bytes each, big-endian) over the SHA-256 of
  every byte before that tag, and the bootloader's key verifies it;
- the end tag comes last and holds the CRC-32 of every byte before its CRC field (only 0xFF
  padding may follow it).

With secure boot on, the bootloader also checks the core itself each time it starts it: the
image's application properties (found through word 13 of its vector table) name an ECDSA P-256
signature, which sits at the address they give and covers the image from its first byte up to
that address. `verify` decompresses the GBL's program data (raw or LZMA) and checks that
signature too, unless `--no-secure-boot` is given.

This module shares no code with the tool that signs (`sign.py`), which drives the vendor's
Commander, so a signed file is never checked only by the program that made it. It needs the
`cryptography` package and nothing else outside the standard library.

Exits 0 when the file passes, 1 when it does not (the reason on stderr), 2 on a usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import lzma
import struct
import sys
import zlib
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

TAG_HEADER = 0x03A617EB
TAG_APPLICATION = 0xF40A0AF4
TAG_BOOTLOADER = 0xF50909F5
TAG_METADATA = 0xF60808F6
TAG_PROG = 0xFE0101FE
TAG_PROG_LZ4 = 0xFD0505FD
TAG_PROG_LZMA = 0xFD0707FD
TAG_ERASEPROG = 0xFD0303FD
TAG_SE_UPGRADE = 0x5EA617EB
TAG_VERSION_DEPENDENCY = 0x76A617EB
TAG_CERTIFICATE = 0xF30B0BF3
TAG_SIGNATURE = 0xF70A0AF7
TAG_END = 0xFC0404FC

TAG_NAMES = {
    TAG_HEADER: "header",
    TAG_APPLICATION: "application",
    TAG_BOOTLOADER: "bootloader",
    TAG_METADATA: "metadata",
    TAG_PROG: "program",
    TAG_PROG_LZ4: "program (lz4)",
    TAG_PROG_LZMA: "program (lzma)",
    TAG_ERASEPROG: "erase and program",
    TAG_SE_UPGRADE: "SE upgrade",
    TAG_VERSION_DEPENDENCY: "version dependency",
    TAG_CERTIFICATE: "certificate",
    TAG_SIGNATURE: "signature",
    TAG_END: "end",
}

GBL_MAJOR_VERSION = 0x03000000
GBL_MAJOR_MASK = 0xFF000000
GBL_TYPE_ENCRYPTED = 0x00000001
GBL_TYPE_SIGNED = 0x00000100

# The application properties struct's magic, and its signature type for ECDSA P-256.
APP_PROPERTIES_MAGIC = bytes.fromhex("13b779fac925ddb7adf3cfe0f1b614b8")
APP_SIGNATURE_ECDSA_P256 = 1
APP_PROPERTIES_WORD = 13  # the vector table word that points at the struct



class GblError(Exception):
    """The file is not one the bootloader would accept; the message says why."""


@dataclass
class Tag:
    tag_id: int
    offset: int  # of the tag's id
    data: bytes

    @property
    def name(self) -> str:
        return TAG_NAMES.get(self.tag_id, f"unknown 0x{self.tag_id:08x}")


@dataclass
class Gbl:
    tags: list[Tag] = field(default_factory=list)
    gbl_type: int = 0
    padding: int = 0

    def find(self, tag_id: int) -> Tag | None:
        return next((t for t in self.tags if t.tag_id == tag_id), None)

    @property
    def signed(self) -> bool:
        return bool(self.gbl_type & GBL_TYPE_SIGNED)


def split(data: bytes) -> Gbl:
    """Split a GBL into its tags up to the end tag, checking only that each tag fits."""
    gbl = Gbl()
    offset = 0
    while True:
        if offset + 8 > len(data):
            raise GblError(f"truncated: no end tag (the file stops at byte {len(data)})")
        tag_id, length = struct.unpack_from("<II", data, offset)
        if offset + 8 + length > len(data):
            raise GblError(
                f"truncated: the {TAG_NAMES.get(tag_id, hex(tag_id))} tag at byte {offset} "
                f"claims {length} bytes, the file has {len(data) - offset - 8}"
            )
        gbl.tags.append(Tag(tag_id, offset, data[offset + 8 : offset + 8 + length]))
        offset += 8 + length
        if tag_id == TAG_END:
            break
    return gbl


def parse(data: bytes) -> Gbl:
    """Split a GBL into its tags and check its structure and CRC; no signature is checked."""
    gbl = split(data)
    end = gbl.tags[-1]
    if len(end.data) != 4:
        raise GblError(f"the end tag holds {len(end.data)} bytes, not a 4-byte CRC")
    # The bootloader runs CRC-32 (zlib's) over the whole file and expects the residue a stored
    # CRC leaves; that is the same as the stored value matching the CRC of what precedes it.
    crc_end = end.offset + 8 + 4
    if struct.unpack("<I", end.data)[0] != zlib.crc32(data[: end.offset + 8]):
        raise GblError("CRC mismatch: the file was changed after its end tag was written")
    tail = data[crc_end:]
    if tail.strip(b"\xff"):
        raise GblError(f"{len(tail)} bytes after the end tag that are not 0xFF padding")
    gbl.padding = len(tail)

    first = gbl.tags[0]
    if first.tag_id != TAG_HEADER or len(first.data) != 8:
        raise GblError("not a GBL: it does not start with a version 3 header tag")
    version, gbl.gbl_type = struct.unpack("<II", first.data)
    if version & GBL_MAJOR_MASK != GBL_MAJOR_VERSION:
        raise GblError(f"GBL format version 0x{version:08x}: only version 3 is supported")
    if gbl.gbl_type & GBL_TYPE_ENCRYPTED:
        raise GblError("encrypted GBLs are not supported")
    if any(t.tag_id == TAG_HEADER for t in gbl.tags[1:]):
        raise GblError("a second header tag")

    sigs = [t for t in gbl.tags if t.tag_id == TAG_SIGNATURE]
    if len(sigs) > 1:
        raise GblError("more than one signature tag")
    if sigs and gbl.tags[-2] is not sigs[0]:
        raise GblError("the signature tag is not the last tag before the end tag")
    return gbl


def load_public_key(pem: bytes) -> ec.EllipticCurvePublicKey:
    """A P-256 public key from PEM; a private key's PEM gives its public half."""
    try:
        key = serialization.load_pem_public_key(pem)
    except ValueError:
        key = serialization.load_pem_private_key(pem, password=None).public_key()
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise GblError("the key is not an ECDSA P-256 key")
    return key


def _ecdsa_ok(key: ec.EllipticCurvePublicKey, r_s: bytes, message: bytes) -> bool:
    r = int.from_bytes(r_s[:32], "big")
    s = int.from_bytes(r_s[32:64], "big")
    try:
        key.verify(utils.encode_dss_signature(r, s), message, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        return False
    return True


def program_image(gbl: Gbl) -> tuple[int, bytes]:
    """The core image the GBL programs: its start address and bytes."""
    progs = [t for t in gbl.tags if t.tag_id in (TAG_PROG, TAG_PROG_LZMA, TAG_PROG_LZ4, TAG_ERASEPROG)]
    if not progs:
        raise GblError("no program data")
    image = b""
    start = -1
    for tag in progs:
        if len(tag.data) < 4:
            raise GblError(f"the {tag.name} tag at byte {tag.offset} has no address")
        address = struct.unpack_from("<I", tag.data)[0]
        body = tag.data[4:]
        if tag.tag_id == TAG_PROG_LZ4:
            raise GblError("LZ4 program data: the core's signature cannot be checked here")
        if tag.tag_id == TAG_PROG_LZMA:
            try:
                body = lzma.decompress(body, format=lzma.FORMAT_ALONE)
            except lzma.LZMAError as e:
                raise GblError(f"the LZMA program data does not decompress: {e}") from None
        if start < 0:
            start = address
        if address != start + len(image):
            raise GblError("program data that is not one contiguous image")
        image += body
    return start, image


def check_secure_boot(start: int, image: bytes, key: ec.EllipticCurvePublicKey) -> None:
    """The check the bootloader makes before it starts the core."""
    vector = APP_PROPERTIES_WORD * 4
    if len(image) < vector + 4:
        raise GblError("the image is too short to hold a vector table")
    props = struct.unpack_from("<I", image, vector)[0] - start
    if not 0 <= props <= len(image) - 28 or image[props : props + 16] != APP_PROPERTIES_MAGIC:
        raise GblError("no application properties where the vector table points")
    _, sig_type, sig_location = struct.unpack_from("<III", image, props + 16)
    if sig_type != APP_SIGNATURE_ECDSA_P256:
        raise GblError(f"the core is not signed for secure boot (signature type {sig_type})")
    at = sig_location - start
    if not 0 < at <= len(image) - 64:
        raise GblError("the core's signature lies outside the image")
    if not _ecdsa_ok(key, image[at : at + 64], image[:at]):
        raise GblError("the core's secure boot signature does not verify with this key")


def verify(data: bytes, key: ec.EllipticCurvePublicKey, secure_boot: bool = True) -> Gbl:
    """Raise GblError unless the bootloader holding `key` would accept and start this GBL."""
    gbl = parse(data)
    sig = gbl.find(TAG_SIGNATURE)
    if sig is None or not gbl.signed:
        raise GblError("unsigned: the bootloader refuses a GBL with no signature")
    if len(sig.data) != 64:
        raise GblError(f"the signature tag holds {len(sig.data)} bytes, not 64")
    if not _ecdsa_ok(key, sig.data, data[: sig.offset]):
        raise GblError("the GBL signature does not verify with this key")
    if secure_boot:
        start, image = program_image(gbl)
        check_secure_boot(start, image, key)
    return gbl


def describe(data: bytes) -> str:
    gbl = parse(data)
    lines = [f"GBL, type 0x{gbl.gbl_type:08x} ({'signed' if gbl.signed else 'unsigned'})"]
    for tag in gbl.tags:
        lines.append(f"  {tag.offset:8d}  {tag.name:20s} {len(tag.data)} bytes")
        if tag.tag_id == TAG_APPLICATION and len(tag.data) >= 12:
            kind, version, caps = struct.unpack_from("<III", tag.data)
            lines.append(f"            type 0x{kind:x}, version 0x{version:08x}, capabilities 0x{caps:x}")
    if gbl.padding:
        lines.append(f"  {gbl.padding} bytes of 0xFF padding")
    digest = hashlib.sha256(data).hexdigest()
    lines.append(f"sha256 {digest}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check a signed GBL the way the bootloader does.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify", help="check a GBL as the bootloader holding --key would")
    v.add_argument("gbl")
    v.add_argument("--key", required=True, help="the public key (PEM) the bootloader holds")
    v.add_argument("--no-secure-boot", action="store_true", help="check the GBL's signature only")
    i = sub.add_parser("info", help="list a GBL's tags")
    i.add_argument("gbl")
    args = ap.parse_args(argv)

    try:
        with open(args.gbl, "rb") as f:
            data = f.read()
        if args.cmd == "info":
            print(describe(data))
            return 0
        with open(args.key, "rb") as f:
            key = load_public_key(f.read())
        verify(data, key, secure_boot=not args.no_secure_boot)
    except GblError as e:
        print(f"gbl: {args.gbl}: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"gbl: {e}", file=sys.stderr)
        return 1
    what = "GBL signature" if args.no_secure_boot else "GBL and secure boot signatures"
    print(f"gbl: {args.gbl}: ok ({what} verify)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
