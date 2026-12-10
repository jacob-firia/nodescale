# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Loading the assertion trust anchors.

The framework's own image ships no keyset and trusts no outside issuer: a
gateway a stranger installs answers only to keys it holds itself. A product
that ships with a cloud names that cloud's keyset file and issuer in its own
image. An optional override file merges on top, so an enrolled gateway learns
its cloud's key, and a broken key is replaced, without an image build.

Every key names the one issuer it may sign for: its entry's ``iss``, or the
issuer the gateway is configured with. A key with neither is not trusted.

The failure posture must not regress: a malformed entry in an operator-supplied
override must not take out the whole trust store, which would lock us out of
the very gateway we are trying to recover.
"""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from src.infrastructure.auth.trust_keyset import load_keyset_file, load_trust_keyset

ISSUER = "example-cloud"
SRC = Path(__file__).resolve().parents[4] / "src"


def _public_jwk(kid: str, **extra: str) -> dict:
    raw = (
        Ed25519PrivateKey.generate()
        .public_key()
        .public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    )
    return {
        "kid": kid,
        "kty": "OKP",
        "crv": "Ed25519",
        "x": base64.urlsafe_b64encode(raw).decode().rstrip("="),
        **extra,
    }


def _write(tmp_path: Path, document: object, name: str = "override.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


@pytest.fixture
def image(tmp_path: Path) -> Path:
    return _write(tmp_path, {"keys": [_public_jwk("image-key")]}, "image.json")


def test_the_framework_ships_no_keyset():
    """No outside key rides along in the framework's source or image."""
    assert not list(SRC.rglob("*keyset*.json"))


def test_with_nothing_configured_no_outside_issuer_is_trusted():
    assert load_trust_keyset() == {}


def test_the_image_keyset_loads_with_the_configured_issuer(image):
    keys = load_trust_keyset(image_keyset=image, issuer=ISSUER)
    assert set(keys) == {"image-key"}
    assert keys["image-key"].source == "image"
    assert keys["image-key"].issuer == ISSUER


def test_an_entry_that_names_its_issuer_keeps_it(tmp_path):
    path = _write(tmp_path, {"keys": [_public_jwk("own", iss="another-cloud"), _public_jwk("plain")]})
    keys = load_trust_keyset(override=path, issuer=ISSUER)
    assert keys["own"].issuer == "another-cloud"
    assert keys["plain"].issuer == ISSUER


def test_a_key_with_no_issuer_is_not_trusted(tmp_path, caplog):
    """The open default: a keyset dropped on a gateway with no issuer set opens nothing."""
    path = _write(tmp_path, {"keys": [_public_jwk("plain"), _public_jwk("own", iss="another-cloud")]})
    with caplog.at_level(logging.WARNING):
        keys = load_trust_keyset(override=path)
    assert set(keys) == {"own"}
    assert any("names no issuer" in r.getMessage() for r in caplog.records)


def test_override_adds_a_key_alongside_the_image_ones(image, tmp_path):
    path = _write(tmp_path, {"keys": [_public_jwk("extra-key")]})
    keys = load_trust_keyset(image_keyset=image, override=path, issuer=ISSUER)
    assert keys["extra-key"].source.startswith("override:")
    # Rotation is an overlap, not a cutover: the old key must survive.
    assert keys["image-key"].source == "image"


def test_override_wins_on_a_kid_collision(image, tmp_path, caplog):
    """The break-glass path: replace a compromised anchor without an image build."""
    baked = load_trust_keyset(image_keyset=image, issuer=ISSUER)
    path = _write(tmp_path, {"keys": [_public_jwk("image-key")]})
    with caplog.at_level(logging.WARNING):
        keys = load_trust_keyset(image_keyset=image, override=path, issuer=ISSUER)
    assert keys["image-key"].source.startswith("override:")
    assert keys["image-key"].public_key != baked["image-key"].public_key
    # Silently swapping a trust anchor would be indistinguishable from an attack.
    assert any("overridden" in r.message for r in caplog.records)


def test_logs_every_loaded_kid_its_source_and_issuer(image, caplog):
    """On a gateway reached only through a slow SSH session, the log is the UI."""
    with caplog.at_level(logging.INFO):
        load_trust_keyset(image_keyset=image, issuer=ISSUER)
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "image-key (image, issuer example-cloud)" in logged


def test_a_missing_image_keyset_is_logged_not_fatal(tmp_path, caplog):
    with caplog.at_level(logging.ERROR):
        assert load_trust_keyset(image_keyset=tmp_path / "gone.json", issuer=ISSUER) == {}
    assert any("missing" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize(
    ("entry", "reason"),
    [
        ({"kid": "k", "kty": "RSA", "crv": "Ed25519", "x": "AAAA"}, "wrong kty"),
        ({"kid": "k", "kty": "OKP", "crv": "P-256", "x": "AAAA"}, "wrong curve"),
        ({"kid": "k", "kty": "OKP", "crv": "Ed25519"}, "no x"),
        ({"kty": "OKP", "crv": "Ed25519", "x": "AAAA"}, "no kid"),
        ({"kid": "k", "kty": "OKP", "crv": "Ed25519", "x": "AAAA"}, "wrong key length"),
        ({"kid": "k", "kty": "OKP", "crv": "Ed25519", "x": "!!!not-base64!!!"}, "undecodable"),
    ],
)
def test_a_bad_entry_is_skipped_not_fatal(image, tmp_path, entry, reason):
    """One malformed row must never empty the trust store and lock us out."""
    path = _write(tmp_path, {"keys": [entry, _public_jwk("good-key")]})
    keys = load_trust_keyset(image_keyset=image, override=path, issuer=ISSUER)
    assert "good-key" in keys, f"a {reason} entry took out the whole keyset"
    assert "k" not in keys
    assert "image-key" in keys


@pytest.mark.parametrize(
    "content", ["{not json", "[]", '"a string"', "null"], ids=["invalid", "array", "string", "null"]
)
def test_an_unreadable_override_falls_back_to_the_image(image, tmp_path, content):
    path = tmp_path / "override.json"
    path.write_text(content, encoding="utf-8")
    keys = load_trust_keyset(image_keyset=image, override=path, issuer=ISSUER)
    assert keys["image-key"].source == "image"


def test_a_trusted_key_verifies_only_its_own_signature(tmp_path):
    private = Ed25519PrivateKey.generate()
    raw = private.public_key().public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    jwk = {"kid": "roundtrip", "kty": "OKP", "crv": "Ed25519", "x": base64.urlsafe_b64encode(raw).decode().rstrip("=")}
    key = load_trust_keyset(override=_write(tmp_path, {"keys": [jwk]}), issuer=ISSUER)["roundtrip"]
    assert key.verify(private.sign(b"message"), b"message") is True
    # Returns False rather than raising: callers branch, they do not catch.
    assert key.verify(private.sign(b"message"), b"different") is False
    assert key.verify(b"garbage", b"message") is False


def test_load_keyset_file_reads_only_that_file(tmp_path):
    keys = load_keyset_file(_write(tmp_path, {"keys": [_public_jwk("only-key")]}), issuer=ISSUER)
    assert keys is not None
    assert set(keys) == {"only-key"}
    assert keys["only-key"].issuer == ISSUER


def test_load_keyset_file_returns_none_for_a_missing_or_unreadable_file(tmp_path):
    assert load_keyset_file(tmp_path / "missing.json") is None
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert load_keyset_file(bad) is None


def test_load_keyset_file_names_its_source(tmp_path):
    path = _write(tmp_path, {"keys": [_public_jwk("k")]})
    assert load_keyset_file(path, issuer=ISSUER)["k"].source == str(path)
    assert load_keyset_file(path, "ble", issuer=ISSUER)["k"].source == "ble"
