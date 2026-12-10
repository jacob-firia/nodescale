# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Application bundles (.fpk): names, and the checks the gateway makes on upload.

The format is the firmware's (``firmware/core/ota/bundle.h``, built by
``firmware/python/tools/bundle.py``)::

    0        "FPK1"
    4        header length H, 32-bit little-endian
    8        the header, a CBOR map of H bytes
    8 + H    the files' bodies, concatenated in the header's order
    N - 32   SHA-256 over bytes 0 to N - 32

The gateway checks what it can know without running the bundle: that it is one,
that its hash holds, that its sizes add up, and that its header names an
application and a version the node can carry. What the core can run (the
``api`` and ``mpy`` versions) is the node's to decide; it reports INCOMPATIBLE.

Three spellings of one bundle, kept in step here:

* the file, ``<app>-<version>.fpk`` in the TFTP root (the name the node fetches);
* the library version and the node's goal, ``<app>@<version>`` (``app.set``,
  ``app.cur``, and the rollout target ``firmwareTargets.app``).

Pure: no I/O.
"""

from __future__ import annotations

import hashlib
import io
import struct
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import cbor2

from src.core.firmware.constants import (
    BUNDLE_APP_PATTERN,
    BUNDLE_FILE_EXTENSION,
    BUNDLE_FILENAME_PATTERN,
    BUNDLE_HASH_LEN,
    BUNDLE_HEADER_MAX,
    BUNDLE_ID_PATTERN,
    BUNDLE_MAGIC,
    BUNDLE_MAX_FILES,
    BUNDLE_PACK_PATTERN,
    BUNDLE_PREFIX_LEN,
    BUNDLE_SIG_LEN,
    BUNDLE_SIG_P256,
    BUNDLE_SIGNED_EXTENSION,
    BUNDLE_VERSION_PATTERN,
)
from src.mesh import bundle_limits

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

__all__ = [
    "BundleError",
    "BundleHeader",
    "bundle_filename",
    "bundle_id",
    "parse_bundle",
    "parse_bundle_filename",
    "parse_bundle_id",
    "sign_bundle",
    "signed_bundle_filename",
    "signed_form_path",
    "signed_form_sha256",
    "validate_bundle_prefix",
]


class BundleError(ValueError):
    """The bytes are not a bundle the gateway will serve; the message says why."""


@dataclass(frozen=True)
class BundleHeader:
    """What a bundle's header says about it."""

    app: str
    version: str
    api: int
    mpy: int
    trial_s: int
    files: tuple[tuple[str, int], ...]
    sha256: str  # the bundle's own hash (after the files, before any signature), hex
    pack: str = ""  # the pack its feature-set keys are read in; "" for none
    sig: int = 0  # the signature scheme its header names (BUNDLE_SIG_P256), or 0: unsigned
    signature: bytes = b""  # the signature after the hash (r then s), or b"" when unsigned

    @property
    def bundle_id(self) -> str:
        """``<app>@<version>``: the library version and the node's goal."""
        return bundle_id(self.app, self.version)

    @property
    def filename(self) -> str:
        return bundle_filename(self.app, self.version)


def bundle_id(app: str, version: str) -> str:
    """``<app>@<version>``."""
    return f"{app}@{version}"


def parse_bundle_id(value: str) -> tuple[str, str] | None:
    """``(app, version)`` from ``<app>@<version>``, or None if it is not one."""
    match = BUNDLE_ID_PATTERN.match(value)
    if not match:
        return None
    return match.group("app"), match.group("version")


def bundle_filename(app: str, version: str) -> str:
    """``<app>-<version>.fpk``: the file the node fetches by TFTP."""
    return f"{app}-{version}{BUNDLE_FILE_EXTENSION}"


def signed_bundle_filename(app: str, version: str) -> str:
    """``<app>-<version>.sfpk``: the signed form, which a core that reads signatures fetches first."""
    return f"{app}-{version}{BUNDLE_SIGNED_EXTENSION}"


def signed_form_path(path: Path) -> Path | None:
    """Where the upload writes the signed form of the bundle at ``path``: the ``.sfpk`` beside
    its ``.fpk``. None when ``path`` is not a bundle's ``.fpk``."""
    if path.suffix != BUNDLE_FILE_EXTENSION:
        return None
    return path.with_suffix(BUNDLE_SIGNED_EXTENSION)


def parse_bundle_filename(filename: str) -> tuple[str, str] | None:
    """``(app, version)`` from ``<app>-<version>.fpk``, or None.

    The first '-' separates them: an application name has none.
    """
    match = BUNDLE_FILENAME_PATTERN.match(filename)
    if not match:
        return None
    return match.group("app"), match.group("version")


def validate_bundle_prefix(first_bytes: bytes) -> bool:
    """Whether the first bytes of an upload begin a bundle (the magic)."""
    return first_bytes[: len(BUNDLE_MAGIC)] == BUNDLE_MAGIC


def _decode_header(raw: bytes) -> Any:
    stream = io.BytesIO(raw)
    try:
        header = cbor2.CBORDecoder(stream).decode()
    except Exception as exc:  # cbor2 raises several types for malformed input
        raise BundleError(f"the header is not CBOR: {exc}") from exc
    if stream.tell() != len(raw):
        raise BundleError("the header length does not match its CBOR map")
    return header


def _text(header: dict[Any, Any], key: str) -> str:
    value = header.get(key)
    if not isinstance(value, str):
        raise BundleError(f"the header has no {key!r}")
    return value


def _uint(header: dict[Any, Any], key: str, default: int | None = None) -> int:
    value: object = header.get(key, default)
    if value is None:
        raise BundleError(f"the header has no {key!r}")
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise BundleError(f"the header's {key!r} is not an unsigned integer")
    return value


def _files(header: dict[Any, Any]) -> tuple[tuple[str, int], ...]:
    raw = header.get("files")
    if not isinstance(raw, list) or not raw:
        raise BundleError("the header lists no files")
    if len(raw) > BUNDLE_MAX_FILES:
        raise BundleError(f"the header lists {len(raw)} files; a bundle holds at most {BUNDLE_MAX_FILES}")
    files: list[tuple[str, int]] = []
    for entry in raw:
        if (
            not isinstance(entry, list)
            or len(entry) != 2
            or not isinstance(entry[0], str)
            or isinstance(entry[1], bool)
            or not isinstance(entry[1], int)
            or entry[1] < 0
        ):
            raise BundleError("a file entry is not [path, length]")
        files.append((entry[0], entry[1]))
    paths = [path for path, _ in files]
    if bundle_limits.REQUIRED_FILE not in paths:
        raise BundleError(f"the bundle carries no {bundle_limits.REQUIRED_FILE}")
    if len(set(paths)) != len(paths):
        raise BundleError("the bundle names a file twice")
    return tuple(files)


def _checked_hash(blob: bytes, hash_at: int, sig: int) -> bytes:
    """The bundle's hash, which sits at ``hash_at`` (after the files), once it is
    checked: the scheme is one a node knows, the hash and any signature end the
    bundle exactly, and the hash matches every byte before it. The signature
    itself is the node's to check, against its site key."""
    if sig not in (0, BUNDLE_SIG_P256):
        raise BundleError(f"signature scheme {sig} is not one a node knows")
    expected = hash_at + BUNDLE_HASH_LEN + (BUNDLE_SIG_LEN if sig == BUNDLE_SIG_P256 else 0)
    if expected != len(blob):
        raise BundleError(
            f"the files, the hash and the signature add up to {expected} bytes, but the bundle is {len(blob)}"
        )
    digest = blob[hash_at : hash_at + BUNDLE_HASH_LEN]
    if hashlib.sha256(blob[:hash_at]).digest() != digest:
        raise BundleError("its SHA-256 does not match its contents (corrupt or truncated)")
    return digest


def parse_bundle(blob: bytes) -> BundleHeader:
    """Check a whole bundle and return its header.

    Raises:
        BundleError: naming the first thing wrong — not a bundle, a hash that
            does not match, a header the node would refuse, or sizes that do
            not add up.
    """
    if not validate_bundle_prefix(blob):
        raise BundleError("not an application bundle (no FPK1 magic)")
    if len(blob) < BUNDLE_PREFIX_LEN + BUNDLE_HASH_LEN:
        raise BundleError("too short to be an application bundle")

    (header_len,) = struct.unpack("<I", blob[4:BUNDLE_PREFIX_LEN])
    if header_len == 0 or header_len > BUNDLE_HEADER_MAX:
        raise BundleError(f"header length {header_len} is outside 1..{BUNDLE_HEADER_MAX}")
    if BUNDLE_PREFIX_LEN + header_len + BUNDLE_HASH_LEN > len(blob):
        raise BundleError("the header runs past the end of the bundle")

    header = _decode_header(blob[BUNDLE_PREFIX_LEN : BUNDLE_PREFIX_LEN + header_len])
    if not isinstance(header, dict):
        raise BundleError("the header is not a CBOR map")

    app = _text(header, "app")
    if not BUNDLE_APP_PATTERN.match(app):
        raise BundleError(f"application name {app!r} is not 1 to 23 of [a-z0-9_]")
    version = _text(header, "version")
    if not BUNDLE_VERSION_PATTERN.match(version):
        raise BundleError(f"version {version!r} is not 1 to 15 of [A-Za-z0-9.+-]")
    api = _uint(header, "api")
    mpy = _uint(header, "mpy", 0)
    trial_s = _uint(header, "trial", bundle_limits.TRIAL_DEFAULT_S)
    if not bundle_limits.trial_ok(trial_s):
        raise BundleError(f"trial {trial_s} s is outside {bundle_limits.TRIAL_MIN_S}..{bundle_limits.TRIAL_MAX_S}")
    files = _files(header)
    pack = header.get("pack", "")
    if not isinstance(pack, str) or not BUNDLE_PACK_PATTERN.match(pack):
        raise BundleError(f"pack {pack!r} is not 0 to 23 of [a-z0-9_]")

    sig = _uint(header, "sig", 0)
    digest = _checked_hash(blob, BUNDLE_PREFIX_LEN + header_len + sum(length for _, length in files), sig)

    return BundleHeader(
        app=app,
        version=version,
        api=api,
        mpy=mpy,
        trial_s=trial_s,
        files=files,
        sha256=digest.hex(),
        pack=pack,
        sig=sig,
        signature=blob[len(blob) - BUNDLE_SIG_LEN :] if sig == BUNDLE_SIG_P256 else b"",
    )


def _signed_body(blob: bytes) -> bytes:
    """The signed form of a valid bundle up to its hash: the header naming the P-256 scheme, then the files."""
    header = parse_bundle(blob)
    (header_len,) = struct.unpack("<I", blob[4:BUNDLE_PREFIX_LEN])
    raw = _decode_header(blob[BUNDLE_PREFIX_LEN : BUNDLE_PREFIX_LEN + header_len])
    raw["sig"] = BUNDLE_SIG_P256
    encoded = cbor2.dumps(raw)
    if len(encoded) > BUNDLE_HEADER_MAX:
        raise BundleError(f"the signed header is {len(encoded)} bytes; the limit is {BUNDLE_HEADER_MAX}")
    files_end = BUNDLE_PREFIX_LEN + header_len + sum(length for _, length in header.files)
    return BUNDLE_MAGIC + struct.pack("<I", len(encoded)) + encoded + blob[BUNDLE_PREFIX_LEN + header_len : files_end]


def signed_form_sha256(blob: bytes) -> str:
    """The SHA-256, hex, of the signed form :func:`sign_bundle` makes of a valid bundle.

    It needs no key: the hash covers the header and files, not the signature. A
    node that installs the signed form reports this hash as its ``app.hash``, not
    the hash of the bundle as uploaded.

    Raises:
        BundleError: ``blob`` is not a valid bundle.
    """
    return hashlib.sha256(_signed_body(blob)).hexdigest()


def sign_bundle(blob: bytes, sign_digest: Callable[[bytes], bytes]) -> bytes:
    """The signed form of a valid bundle: its header naming the P-256 scheme, then
    the files, the hash of all of that, and ``sign_digest(hash)`` (r then s).

    Any signature ``blob`` already has is replaced. The header is re-encoded with
    every key it had, so the node reads the same application from either form.

    Raises:
        BundleError: ``blob`` is not a valid bundle.
    """
    body = _signed_body(blob)
    digest = hashlib.sha256(body).digest()
    signature = sign_digest(digest)
    if len(signature) != BUNDLE_SIG_LEN:
        raise BundleError(f"a P-256 signature is {BUNDLE_SIG_LEN} bytes, not {len(signature)}")
    return body + digest + signature
