# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""ECDSA P-256 signing: what the gateway signs with its site key, and how a signature is checked.

Pure functions over the ``cryptography`` package; the key itself is kept by the
caller. The forms are the node's (``firmware/core/crypto_port.h``): a public key
is the curve point's X then Y, 32 bytes each, big-endian, and a signature is r
then s, 32 bytes each, big-endian.
"""

from .signing import (
    POINT_LEN,
    SIGNATURE_LEN,
    fingerprint,
    generate_private_key,
    load_private_key,
    private_key_pem,
    public_point,
    sign_digest,
    verify_digest,
)

__all__ = [
    "POINT_LEN",
    "SIGNATURE_LEN",
    "fingerprint",
    "generate_private_key",
    "load_private_key",
    "private_key_pem",
    "public_point",
    "sign_digest",
    "verify_digest",
]
