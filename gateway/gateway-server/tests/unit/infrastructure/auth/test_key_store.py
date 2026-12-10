# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's own signing keys: made once per purpose, kept 0600, refused when others can read them."""

from __future__ import annotations

import hashlib
import stat
from typing import TYPE_CHECKING

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import Prehashed, encode_dss_signature

from src.infrastructure.auth.key_store import KeyStore, KeyStoreError

if TYPE_CHECKING:
    from pathlib import Path


def test_a_key_is_made_on_first_use_and_kept(tmp_path: Path) -> None:
    folder = tmp_path / "keys"
    key = KeyStore(folder, "gw").signing_key("agent")
    path = folder / "agent.key"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    # A new store over the same folder (a restart) reads the same key back.
    again = KeyStore(folder, "gw").signing_key("agent")
    assert again.kid == key.kid
    assert key.kid.startswith("agent-")
    assert key.issuer == "gw"


def test_each_purpose_has_its_own_key(tmp_path: Path) -> None:
    store = KeyStore(tmp_path, "gw")
    assert store.signing_key("agent").kid != store.signing_key("site").kid


def test_nothing_is_made_until_asked(tmp_path: Path) -> None:
    store = KeyStore(tmp_path / "keys", "gw")
    assert store.existing_key("agent") is None
    assert not (tmp_path / "keys").exists()


def test_a_key_others_can_read_is_refused(tmp_path: Path) -> None:
    KeyStore(tmp_path, "gw").signing_key("agent")
    (tmp_path / "agent.key").chmod(0o644)
    with pytest.raises(KeyStoreError, match="readable by others"):
        KeyStore(tmp_path, "gw").signing_key("agent")


def test_a_file_that_is_not_a_key_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "agent.key"
    path.write_text("not a key")
    path.chmod(0o600)
    with pytest.raises(KeyStoreError, match="not a PEM"):
        KeyStore(tmp_path, "gw").signing_key("agent")


def test_rotating_replaces_the_key(tmp_path: Path) -> None:
    store = KeyStore(tmp_path, "gw")
    old = store.signing_key("agent")
    new = store.rotate("agent")
    assert new.kid != old.kid
    assert KeyStore(tmp_path, "gw").signing_key("agent").kid == new.kid
    # The old key's signature no longer verifies under the new key.
    assert not new.anchor.verify(old.sign(b"m"), b"m")
    assert new.anchor.verify(new.sign(b"m"), b"m")


@pytest.mark.parametrize("purpose", ["", "../x", "Agent", "a" * 33])
def test_a_purpose_must_be_a_plain_name(tmp_path: Path, purpose: str) -> None:
    with pytest.raises(ValueError, match="not a key purpose"):
        KeyStore(tmp_path, "gw").signing_key(purpose)


# -- A purpose that signs with P-256 (what a node's Secure Engine checks) --------------


def _p256_store(tmp_path: Path) -> KeyStore:
    return KeyStore(tmp_path, "gw", algorithms={"site": "p256"})


def test_a_p256_purpose_gets_a_p256_key_and_others_stay_ed25519(tmp_path: Path) -> None:
    store = _p256_store(tmp_path)
    site, agent = store.signing_key("site"), store.signing_key("agent")
    assert (site.algorithm, agent.algorithm) == ("p256", "ed25519")
    assert isinstance(site.private_key, ec.EllipticCurvePrivateKey)
    assert isinstance(site.private_key.curve, ec.SECP256R1)
    raw = site.public_bytes()
    assert len(raw) == 65
    assert raw[0] == 4  # uncompressed point: 0x04, then X and Y
    assert len(agent.public_bytes()) == 32
    assert site.kid.startswith("site-")
    # Kept across stores: the same file reads back as the same key.
    assert _p256_store(tmp_path).signing_key("site").kid == site.kid


def test_a_p256_signature_is_raw_r_and_s_that_its_anchor_verifies(tmp_path: Path) -> None:
    key = _p256_store(tmp_path).signing_key("site")
    signature = key.sign(b"a message")
    assert len(signature) == 64
    assert key.anchor.verify(signature, b"a message")
    assert not key.anchor.verify(signature, b"another message")
    assert not key.anchor.verify(signature[:-1], b"a message")
    assert not key.anchor.verify(bytes(64), b"a message")


def test_sign_digest_signs_the_digest_as_prehashed(tmp_path: Path) -> None:
    key = _p256_store(tmp_path).signing_key("site")
    digest = hashlib.sha256(b"a bundle's bytes").digest()
    signature = key.sign_digest(digest)
    assert len(signature) == 64
    r, s = int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big")
    public = key.private_key.public_key()
    assert isinstance(public, ec.EllipticCurvePublicKey)
    # Verifies as a signature over the digest itself, not over a hash of it.
    public.verify(encode_dss_signature(r, s), digest, ec.ECDSA(Prehashed(hashes.SHA256())))
    # Hashing the message once with sign() lands on the same check.
    assert key.anchor.verify(key.sign(b"a bundle's bytes"), b"a bundle's bytes")


def test_sign_digest_refuses_an_ed25519_key_and_a_digest_of_the_wrong_size(tmp_path: Path) -> None:
    store = _p256_store(tmp_path)
    with pytest.raises(TypeError, match="Ed25519"):
        store.signing_key("agent").sign_digest(bytes(32))
    with pytest.raises(ValueError, match="32 bytes"):
        store.signing_key("site").sign_digest(bytes(31))


def test_a_key_file_of_the_wrong_type_for_its_purpose_is_refused(tmp_path: Path) -> None:
    KeyStore(tmp_path, "gw").signing_key("site")  # an Ed25519 file under the site purpose
    with pytest.raises(KeyStoreError, match="p256 key"):
        _p256_store(tmp_path).signing_key("site")

    other = tmp_path / "other"
    _p256_store(other).signing_key("site")
    with pytest.raises(KeyStoreError, match="ed25519 key"):
        KeyStore(other, "gw").signing_key("site")


def test_rotating_a_p256_purpose_makes_a_new_p256_key(tmp_path: Path) -> None:
    store = _p256_store(tmp_path)
    old = store.signing_key("site")
    new = store.rotate("site")
    assert new.algorithm == "p256"
    assert new.kid != old.kid
    assert not new.anchor.verify(old.sign(b"m"), b"m")
