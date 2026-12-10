#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Remake the signed-bundle vectors in this folder.

    uv run --no-project --with cryptography==44.0.0 python3 shared/bundle/vectors/make_vectors.py

Every parser of the bundle format reads these files and must reach the verdict
vectors.txt gives for each: the builder and reader (firmware/python/tools/bundle.py),
the gateway's upload check (bundle_rules.py), and the node's (core/ota/bundle.c
and bundle_sig.c, in firmware/core/tests/test_bundle.c). The bundles are made
by bundle.py itself, so a builder that drifts from the format fails here first.

The two keys are derived from fixed text, so no private key is stored: anyone
can sign as them, and that is the point of a test key. ECDSA signatures are
random, so a remake changes every signed file; commit them together.

vectors.txt columns, one bundle a line:

    file     the bundle
    check    what checking its structure and hash gives: ok, size (the files,
             hash and signature do not add up), scheme (a signature scheme no
             node knows), hash (the hash does not match)
    sig      the scheme its header names, 0 or 1; - when check is not ok
    dev      what a dev build does with it: accept; - when check is not ok
    secure   what a secure build holding site-key does with it: accept,
             unsigned, bad; - when check is not ok. With no site key stored, a
             secure build refuses every one (no-key).
"""

from __future__ import annotations

import hashlib
import os
import struct
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "firmware", "python", "tools"))

import bundle  # noqa: E402

MAIN_PY = b"import nodescale\nnodescale.sys.ready()\n"
LIB = b"VALUE = 1\n"


class DerivedSigner:
    """sign.py's Signer, for a key derived from text (test keys only)."""

    def __init__(self, label: str):
        scalar = int.from_bytes(hashlib.sha256(label.encode()).digest(), "big")
        self._key = ec.derive_private_key(scalar, ec.SECP256R1())

    def public_key(self):
        return self._key.public_key()

    def sign_digest(self, digest: bytes) -> bytes:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import utils

        return self._key.sign(digest, ec.ECDSA(utils.Prehashed(hashes.SHA256())))


SITE = DerivedSigner("nodescale bundle vectors: site key")
OTHER = DerivedSigner("nodescale bundle vectors: another key")


def rehash(blob: bytes, hash_at: int) -> bytes:
    """The bundle with its hash recomputed over the (changed) bytes before it."""
    return blob[:hash_at] + hashlib.sha256(blob[:hash_at]).digest() + blob[hash_at + bundle.HASH_LEN :]


def vectors() -> list[tuple[str, bytes, str, str, str, str]]:
    header = {"app": "envsensor", "version": "0.3.0", "api": 1}
    bodies = [("main.py", MAIN_PY), ("lib/sensor.py", LIB)]
    unsigned = bundle.assemble(header, bodies)
    signed = bundle.assemble(header, bodies, SITE)
    at = len(signed) - bundle.HASH_LEN - bundle.SIG_LEN

    tampered = bytearray(signed)
    tampered[at - 2] ^= 0x01  # a byte of the sensor module, rehashed: only the signature tells
    tampered = rehash(bytes(tampered), at)

    corrupt = bytearray(signed)
    corrupt[at - 2] ^= 0x01  # the same byte, not rehashed

    scheme_header = dict(header, sig=2)  # a scheme no node knows, 64 bytes after the hash
    h = bundle.cbor(dict(scheme_header, files=[[p, len(d)] for p, d in bodies]))
    body = bundle.MAGIC + struct.pack("<I", len(h)) + h + b"".join(d for _, d in bodies)
    unknown = body + hashlib.sha256(body).digest() + bytes(bundle.SIG_LEN)

    return [
        ("signed.fpk", signed, "ok", "1", "accept", "accept"),
        ("unsigned.fpk", unsigned, "ok", "0", "accept", "unsigned"),
        ("tampered.fpk", tampered, "ok", "1", "accept", "bad"),
        ("wrong-key.fpk", bundle.assemble(header, bodies, OTHER), "ok", "1", "accept", "bad"),
        ("corrupt.fpk", bytes(corrupt), "hash", "-", "-", "-"),
        ("no-signature.fpk", signed[: -bundle.SIG_LEN], "size", "-", "-", "-"),
        ("trailing.fpk", unsigned + bytes(bundle.SIG_LEN), "size", "-", "-", "-"),
        ("unknown-scheme.fpk", unknown, "scheme", "-", "-", "-"),
    ]


def main() -> int:
    pub = SITE.public_key()
    with open(os.path.join(HERE, "site-key.pub.pem"), "wb") as f:
        f.write(pub.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    point = pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)[1:]
    with open(os.path.join(HERE, "site-key.hex"), "w") as f:
        f.write(point.hex() + "\n")
    lines = ["# file check sig dev secure (make_vectors.py says what each column means)"]
    for name, blob, check, sig, dev, secure in vectors():
        with open(os.path.join(HERE, name), "wb") as f:
            f.write(blob)
        lines.append(f"{name} {check} {sig} {dev} {secure}")
    with open(os.path.join(HERE, "vectors.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("wrote %d vectors and site-key" % (len(lines) - 1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
