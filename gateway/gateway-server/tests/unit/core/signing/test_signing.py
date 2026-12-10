# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's P-256 signing agrees with the node's forms and the shared bundle vectors."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from src.core import signing
from src.core.firmware.rules.bundle_rules import parse_bundle

pytestmark = pytest.mark.unit

_VECTORS = Path(__file__).resolve().parents[6] / "shared" / "bundle" / "vectors"  # the framework root


def _vector_site_key() -> ec.EllipticCurvePrivateKey:
    """The vectors' site key: make_vectors.py derives it from this text, so anyone can sign as it."""
    scalar = int.from_bytes(hashlib.sha256(b"nodescale bundle vectors: site key").digest(), "big")
    return ec.derive_private_key(scalar, ec.SECP256R1())


def test_sign_then_verify() -> None:
    key = signing.generate_private_key()
    digest = hashlib.sha256(b"a bundle").digest()
    sig = signing.sign_digest(key, digest)
    assert len(sig) == signing.SIGNATURE_LEN
    assert signing.verify_digest(signing.public_point(key), digest, sig)
    assert not signing.verify_digest(signing.public_point(key), hashlib.sha256(b"another").digest(), sig)
    assert not signing.verify_digest(signing.public_point(signing.generate_private_key()), digest, sig)


@pytest.mark.parametrize(
    ("point", "sig"),
    [(b"\x00" * 64, b"\x01" * 64), (b"\x01" * 63, b"\x01" * 64), (None, b"\x01" * 63), (None, b"\x00" * 64)],
)
def test_malformed_input_is_refused_never_raised(point: bytes | None, sig: bytes) -> None:
    key = signing.generate_private_key()
    assert not signing.verify_digest(point or signing.public_point(key), b"\x00" * 32, sig)


def test_a_digest_must_be_sha256() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        signing.sign_digest(signing.generate_private_key(), b"short")


def test_pem_round_trip_and_fingerprint() -> None:
    key = signing.generate_private_key()
    again = signing.load_private_key(signing.private_key_pem(key))
    assert signing.public_point(again) == signing.public_point(key)
    assert signing.fingerprint(again) == signing.fingerprint(key.public_key())
    assert len(signing.fingerprint(key)) == 64
    other = signing.private_key_pem(ec.generate_private_key(ec.SECP384R1()))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="P-256"):
        signing.load_private_key(other)


def test_the_vectors_site_key_is_the_one_derived() -> None:
    assert signing.public_point(_vector_site_key()).hex() == (_VECTORS / "site-key.hex").read_text().strip()


def test_the_signed_vector_verifies_and_the_wrong_key_one_does_not() -> None:
    point = bytes.fromhex((_VECTORS / "site-key.hex").read_text().strip())
    for name, ok in (("signed.fpk", True), ("wrong-key.fpk", False), ("tampered.fpk", False)):
        blob = (_VECTORS / name).read_bytes()
        header = parse_bundle(blob)
        assert signing.verify_digest(point, bytes.fromhex(header.sha256), blob[-signing.SIGNATURE_LEN :]) is ok, name
