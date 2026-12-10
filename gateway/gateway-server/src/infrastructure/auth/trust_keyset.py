# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Trust anchors for signed gateway session assertions.

The gateway holds only PUBLIC keys for an outside issuer, so it can check that
the issuer signed an assertion but can never mint one in its name. That
asymmetry is the point: a shared secret would have made every gateway in the
fleet a forging oracle, and gateways sit on sites their maker does not
physically control.

Every key names the one issuer it may sign for. A keyset entry may carry its
own ``iss``; an entry that does not takes the issuer the gateway is configured
with, and with none configured it is skipped. The framework's default trusts no
outside issuer at all: a gateway a stranger installs answers only to keys it
holds itself. A product that ships with a cloud names that cloud's keyset file
and issuer in its own image.

An optional override file merges on top, keyed by ``kid``. It is how an
enrolled gateway learns its cloud's key without an image build, and how a
developer points a local gateway at a throwaway test key.
"""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

log = logging.getLogger(__name__)

#: Raw Ed25519 public keys are exactly 32 bytes (RFC 8032 §5.1.5). Anything else
#: is a malformed entry, and saying so beats a confusing failure at verify time.
ED25519_PUBLIC_KEY_BYTES = 32


@dataclass(frozen=True)
class TrustedKey:
    """One trust anchor: the issuer it may sign for, and where it came from (for the startup log)."""

    kid: str
    public_key: Ed25519PublicKey
    source: str
    issuer: str

    def verify(self, signature: bytes, message: bytes) -> bool:
        """Check a detached Ed25519 signature. False rather than raising."""
        try:
            self.public_key.verify(signature, message)
        except InvalidSignature:
            return False
        return True


def _b64url_decode(value: str) -> bytes:
    """Decode base64url without padding (JOSE omits it — RFC 7515 Appendix C)."""
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _parse_keys(document: Any, source: str, issuer: str | None) -> dict[str, TrustedKey]:
    """Turn one keyset document into kid -> TrustedKey.

    An entry's own ``iss`` names its issuer; otherwise *issuer* does. An entry
    with neither is skipped, so a key never trusts an issuer nobody named.
    Malformed entries are skipped with a warning rather than raising: one bad
    row in an operator-supplied override must not take out the whole trust
    store, which would lock us out of the very gateway we are trying to reach.
    """
    if not isinstance(document, dict):
        log.warning("Assertion keyset at %s is not an object — ignoring", source)
        return {}

    keys: dict[str, TrustedKey] = {}
    for entry in document.get("keys", []):
        if not isinstance(entry, dict):
            continue
        kid = entry.get("kid")
        x = entry.get("x")
        if not kid or not x:
            log.warning("Assertion keyset entry in %s missing kid or x — skipped", source)
            continue
        # Pin the key type. An entry claiming some other curve would otherwise be
        # fed to Ed25519PublicKey and fail obscurely.
        if entry.get("kty") != "OKP" or entry.get("crv") != "Ed25519":
            log.warning("Assertion key %s in %s is not OKP/Ed25519 — skipped", kid, source)
            continue
        try:
            raw = _b64url_decode(x)
        except (ValueError, TypeError):
            log.warning("Assertion key %s in %s has undecodable x — skipped", kid, source)
            continue
        if len(raw) != ED25519_PUBLIC_KEY_BYTES:
            log.warning(
                "Assertion key %s in %s is %d bytes, expected %d — skipped",
                kid,
                source,
                len(raw),
                ED25519_PUBLIC_KEY_BYTES,
            )
            continue
        entry_issuer = entry.get("iss")
        key_issuer = entry_issuer if isinstance(entry_issuer, str) and entry_issuer else issuer
        if not key_issuer:
            log.warning("Assertion key %s in %s names no issuer and none is configured — skipped", kid, source)
            continue
        keys[kid] = TrustedKey(
            kid=kid,
            public_key=Ed25519PublicKey.from_public_bytes(raw),
            source=source,
            issuer=key_issuer,
        )
    return keys


def _load_document(path: Path) -> Any | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("Could not read assertion keyset %s: %s", path, exc)
        return None


def load_keyset_file(
    path: str | Path, source: str | None = None, *, issuer: str | None = None
) -> dict[str, TrustedKey] | None:
    """Read one keyset file, and only that file.

    For a service whose trust anchors are exactly one file. *issuer* is the
    issuer for entries that name none. Returns ``None`` when the file is missing
    or unreadable (an unreadable one is logged), so the caller decides whether
    that is normal or fatal; malformed entries are skipped as in
    ``load_trust_keyset``.
    """
    path = Path(path)
    document = _load_document(path)
    if document is None:
        return None
    return _parse_keys(document, source or str(path), issuer)


def load_trust_keyset(
    *,
    image_keyset: str | Path | None = None,
    override: str | Path | None = None,
    issuer: str | None = None,
) -> dict[str, TrustedKey]:
    """Build the trust store: the image's keyset, then the override merged over it.

    Args:
        image_keyset: The keyset a product's image ships, if it ships one. The
            framework's own image ships none.
        override: Optional operator-supplied keyset. Entries here win on a
            ``kid`` collision, so a compromised key can be replaced on a
            running gateway without an image build. A missing file is not an
            error: no override is the normal case.
        issuer: The issuer for entries in either file that name none.

    Returns:
        kid -> TrustedKey. Empty means no outside issuer can open a session
        here, which is the framework's default.
    """
    keys: dict[str, TrustedKey] = {}
    if image_keyset:
        image = load_keyset_file(image_keyset, "image", issuer=issuer)
        if image is None:
            log.error("The image's assertion keyset is missing at %s", image_keyset)
        else:
            keys.update(image)

    if override:
        path = Path(override)
        overrides = load_keyset_file(path, f"override:{path}", issuer=issuer)
        if overrides is not None:
            for kid in overrides.keys() & keys.keys():
                log.warning("Assertion key %s overridden by %s", kid, path)
            keys.update(overrides)

    if keys:
        # "Which key is this box trusting" must be answerable from logs alone —
        # on a gateway we may only reach through a slow SSH session.
        log.info(
            "Loaded %d assertion trust key(s): %s",
            len(keys),
            ", ".join(f"{k.kid} ({k.source}, issuer {k.issuer})" for k in keys.values()),
        )
    else:
        log.info("No outside issuer is trusted: only this gateway's own keys open sessions")
    return keys
