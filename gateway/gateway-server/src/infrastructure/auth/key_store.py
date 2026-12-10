# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's own signing keys, on the data volume: one Ed25519 key per purpose.

A gateway signs some tokens itself (an agent's sign-in, later the site's own
statements) so that an owner can connect an agent with no cloud at all. Each
purpose has one key, made the first time it is needed and kept as a PKCS#8
PEM file readable by the gateway's user only. A purpose's algorithm is fixed
when the store is built: Ed25519 unless the store names another for it (P-256,
for a signature a node's Secure Engine checks), and a key file of the wrong
type for its purpose is refused rather than used. One store holds every purpose's
key, so there is one place keys live and one mode check: a key file anyone else
could read is refused rather than used, since a key others can read signs for
them too.

Rotating a purpose's key replaces it, so everything the old key signed stops
verifying at once: that is how every token from one key is revoked together.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import re
import stat
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.utils import Prehashed, decode_dss_signature, encode_dss_signature

from src.infrastructure.providers.gateway.wsbrd_config_writer import atomic_write

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

log = logging.getLogger(__name__)

KEY_FILE_MODE = 0o600
KEY_FOLDER_MODE = 0o700

_PURPOSE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")

Algorithm = Literal["ed25519", "p256"]
PrivateKey = Ed25519PrivateKey | ec.EllipticCurvePrivateKey
PublicKey = Ed25519PublicKey | ec.EllipticCurvePublicKey
_P256_COORDINATE_BYTES = 32


def _public_bytes(public_key: PublicKey) -> bytes:
    """The raw public key: 32 bytes for Ed25519, the 65-byte uncompressed point for P-256."""
    if isinstance(public_key, Ed25519PublicKey):
        return public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


class KeyStoreError(RuntimeError):
    """A key file the gateway will not use: readable by others, or not a key."""


@dataclass(frozen=True)
class SigningKey:
    """One purpose's key: its id, the issuer it signs as, its algorithm, and the private half that signs."""

    kid: str
    issuer: str
    private_key: PrivateKey
    algorithm: Algorithm = "ed25519"

    def sign(self, message: bytes) -> bytes:
        """Ed25519's 64-byte signature, or P-256 ECDSA over SHA-256 as raw r||s (64 bytes, JWS ES256's form)."""
        if isinstance(self.private_key, Ed25519PrivateKey):
            return self.private_key.sign(message)
        r, s = decode_dss_signature(self.private_key.sign(message, ec.ECDSA(hashes.SHA256())))
        return r.to_bytes(_P256_COORDINATE_BYTES, "big") + s.to_bytes(_P256_COORDINATE_BYTES, "big")

    def sign_digest(self, digest: bytes) -> bytes:
        """P-256 ECDSA over a SHA-256 digest the caller already holds, as raw r||s (64 bytes).

        The digest is signed as prehashed, not hashed again, so a signature over a
        bundle's digest verifies against that bundle. Ed25519 has no prehashed form
        here and refuses.

        Raises:
            TypeError: An Ed25519 key.
            ValueError: A digest that is not 32 bytes.
        """
        if isinstance(self.private_key, Ed25519PrivateKey):
            raise TypeError(f"the {self.kid} key is Ed25519, which signs messages, not digests")
        if len(digest) != hashes.SHA256.digest_size:
            raise ValueError(f"a SHA-256 digest is {hashes.SHA256.digest_size} bytes, not {len(digest)}")
        der = self.private_key.sign(digest, ec.ECDSA(Prehashed(hashes.SHA256())))
        r, s = decode_dss_signature(der)
        return r.to_bytes(_P256_COORDINATE_BYTES, "big") + s.to_bytes(_P256_COORDINATE_BYTES, "big")

    def public_bytes(self) -> bytes:
        """The raw public key: 32 bytes for Ed25519, the 65-byte uncompressed point for P-256."""
        return _public_bytes(self.private_key.public_key())

    @property
    def anchor(self) -> OwnKey:
        """The public half, as a trust anchor the verifier accepts."""
        return OwnKey(kid=self.kid, issuer=self.issuer, public_key=self.private_key.public_key())


@dataclass(frozen=True)
class OwnKey:
    """The public half of one of the gateway's own keys, with the issuer it signs as."""

    kid: str
    issuer: str
    public_key: PublicKey
    source: str = "own"

    def verify(self, signature: bytes, message: bytes) -> bool:
        try:
            if isinstance(self.public_key, Ed25519PublicKey):
                self.public_key.verify(signature, message)
            else:
                if len(signature) != 2 * _P256_COORDINATE_BYTES:
                    return False
                r = int.from_bytes(signature[:_P256_COORDINATE_BYTES], "big")
                s = int.from_bytes(signature[_P256_COORDINATE_BYTES:], "big")
                self.public_key.verify(encode_dss_signature(r, s), message, ec.ECDSA(hashes.SHA256()))
        except InvalidSignature:
            return False
        return True


def _kid(purpose: str, private_key: PrivateKey) -> str:
    raw = _public_bytes(private_key.public_key())
    digest = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode("ascii").rstrip("=")
    return f"{purpose}-{digest[:12]}"


class KeyStore:
    """The gateway's signing keys in one folder, each made on first use.

    Args:
        folder: Where the key files live; made (mode 0700) when the first key is.
        issuer: The issuer every key here signs as.
        algorithms: Each purpose that is not Ed25519, and its algorithm (``"p256"``).
    """

    def __init__(self, folder: Path, issuer: str, *, algorithms: Mapping[str, Algorithm] | None = None) -> None:
        self._folder = folder
        self._issuer = issuer
        self._algorithms: dict[str, Algorithm] = dict(algorithms or {})
        self._keys: dict[str, SigningKey] = {}
        self._lock = threading.Lock()

    @property
    def issuer(self) -> str:
        return self._issuer

    def _path(self, purpose: str) -> Path:
        if not _PURPOSE.match(purpose):
            raise ValueError(f"not a key purpose: {purpose!r}")
        return self._folder / f"{purpose}.key"

    def _read(self, purpose: str, path: Path) -> SigningKey:
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise KeyStoreError(
                f"{path} is readable by others (mode {mode:o}); the gateway will not sign with it. "
                f"Set it to {KEY_FILE_MODE:o}, or remove it to make a new key."
            )
        try:
            private_key = serialization.load_pem_private_key(path.read_bytes(), password=None)
        except ValueError as exc:
            raise KeyStoreError(f"{path} is not a PEM private key") from exc
        algorithm = self.algorithm(purpose)
        key: PrivateKey
        if (algorithm == "ed25519" and isinstance(private_key, Ed25519PrivateKey)) or (
            algorithm == "p256"
            and isinstance(private_key, ec.EllipticCurvePrivateKey)
            and isinstance(private_key.curve, ec.SECP256R1)
        ):
            key = private_key
        else:
            raise KeyStoreError(f"{path} is not the {algorithm} key the {purpose!r} purpose signs with")
        private_key = key
        return SigningKey(
            kid=_kid(purpose, private_key), issuer=self._issuer, private_key=private_key, algorithm=algorithm
        )

    def algorithm(self, purpose: str) -> Algorithm:
        """The algorithm the purpose's key uses: Ed25519 unless the store names another."""
        return self._algorithms.get(purpose, "ed25519")

    def _write(self, purpose: str, path: Path) -> SigningKey:
        algorithm = self.algorithm(purpose)
        private_key: PrivateKey = (
            Ed25519PrivateKey.generate() if algorithm == "ed25519" else ec.generate_private_key(ec.SECP256R1())
        )
        self._folder.mkdir(mode=KEY_FOLDER_MODE, parents=True, exist_ok=True)
        pem = private_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        atomic_write(path, pem, mode=KEY_FILE_MODE)
        key = SigningKey(
            kid=_kid(purpose, private_key), issuer=self._issuer, private_key=private_key, algorithm=algorithm
        )
        log.info("Made the gateway's %s signing key %s in %s", purpose, key.kid, self._folder)
        return key

    def signing_key(self, purpose: str) -> SigningKey:
        """The purpose's key, made and saved the first time it is asked for."""
        with self._lock:
            if purpose in self._keys:
                return self._keys[purpose]
            path = self._path(purpose)
            key = self._read(purpose, path) if path.exists() else self._write(purpose, path)
            self._keys[purpose] = key
            return key

    def existing_key(self, purpose: str) -> SigningKey | None:
        """The purpose's key if one has been made, without making one."""
        with self._lock:
            if purpose in self._keys:
                return self._keys[purpose]
            path = self._path(purpose)
            if not path.exists():
                return None
            key = self._read(purpose, path)
            self._keys[purpose] = key
            return key

    def rotate(self, purpose: str) -> SigningKey:
        """Replace the purpose's key with a new one; everything the old key signed stops verifying."""
        with self._lock:
            key = self._write(purpose, self._path(purpose))
            old = self._keys.get(purpose)
            self._keys[purpose] = key
        log.warning(
            "Rotated the gateway's %s signing key: %s replaces %s",
            purpose,
            key.kid,
            old.kid if old else "the saved key",
        )
        return key
