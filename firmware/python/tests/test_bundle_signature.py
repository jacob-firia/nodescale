# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""bundle.py signs a bundle and reads every shared signed-bundle vector as the node does.

    uv run --no-project --with pytest==8.4.2 --with cryptography==44.0.0 \
        python -m pytest -q firmware/python/tests/test_bundle_signature.py

The vectors in shared/bundle/vectors are read by every parser of the format
(this tool, the gateway's upload check, the node's in core/tests/test_bundle.c),
each held to vectors.txt; make_vectors.py says what its columns mean.
"""

import os
import sys

import pytest
from cryptography.hazmat.primitives import serialization

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(os.path.dirname(HERE), "tools")
VECTORS = os.path.abspath(os.path.join(HERE, "..", "..", "..", "shared", "bundle", "vectors"))
sys.path.insert(0, TOOLS)
sys.path.insert(0, VECTORS)

import bundle  # noqa: E402
import make_vectors  # noqa: E402

# What read() raises for each structural verdict, and for each secure-build refusal.
CHECK_ERRORS = {"size": "sizes do not add up", "scheme": "an unknown signature scheme", "hash": "hash mismatch"}
SECURE_ERRORS = {"unsigned": "unsigned", "bad": "bad signature"}


def _rows():
    with open(os.path.join(VECTORS, "vectors.txt")) as f:
        return [line.split() for line in f if line.strip() and not line.startswith("#")]


def _site_key():
    with open(os.path.join(VECTORS, "site-key.pub.pem"), "rb") as f:
        return serialization.load_pem_public_key(f.read())


def _blob(name):
    with open(os.path.join(VECTORS, name), "rb") as f:
        return f.read()


@pytest.mark.parametrize("name,check,sig,dev,secure", _rows(), ids=lambda v: str(v))
def test_each_vector_reads_as_vectors_txt_says(name, check, sig, dev, secure):
    blob = _blob(name)
    if check != "ok":
        for key in (None, _site_key()):
            with pytest.raises(ValueError, match=CHECK_ERRORS[check]):
                bundle.read(blob, key)
        return
    header, files = bundle.read(blob)  # unchecked, as a dev build installs it
    assert dev == "accept"
    assert header.get("sig", 0) == int(sig)
    assert files["main.py"] == make_vectors.MAIN_PY
    if secure == "accept":
        assert bundle.read(blob, _site_key())[1] == files
    else:
        with pytest.raises(ValueError, match=SECURE_ERRORS[secure]):
            bundle.read(blob, _site_key())


def test_the_vectors_are_the_ones_make_vectors_makes():
    """Remade, every vector reaches the same verdict (signatures are random, so not the same bytes)."""
    rows = {r[0]: r[1:] for r in _rows()}
    made = make_vectors.vectors()
    assert sorted(rows) == sorted(v[0] for v in made)
    for name, blob, *verdicts in made:
        assert rows[name] == verdicts, name
        if verdicts[0] == "ok" and verdicts[1] == "0":
            assert blob == _blob(name)  # an unsigned bundle has no randomness


def test_site_key_files_agree():
    point = _site_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)[1:]
    with open(os.path.join(VECTORS, "site-key.hex")) as f:
        assert f.read().strip() == point.hex()
    assert point == make_vectors.SITE.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )[1:]


def test_sign_then_read_back():
    """sign() turns an unsigned bundle into one the site key's node installs, with the same files."""
    unsigned = _blob("unsigned.fpk")
    signed = bundle.sign(unsigned, make_vectors.SITE)
    header, files = bundle.read(signed, _site_key())
    assert header["sig"] == bundle.SIG_P256 and files == bundle.read(unsigned)[1]
    sig_entry = len(bundle.cbor({"sig": 1})) - 1  # the header's "sig" key and value, without the map's head
    assert len(signed) == len(unsigned) + sig_entry + bundle.SIG_LEN
    with pytest.raises(ValueError, match="bad signature"):
        bundle.read(bundle.sign(unsigned, make_vectors.OTHER), _site_key())
    # Re-signing replaces the signature: one header key, one signature.
    again = bundle.sign(signed, make_vectors.OTHER)
    assert len(again) == len(signed)
    with pytest.raises(ValueError, match="bad signature"):
        bundle.read(again, _site_key())


def test_stripping_the_signature_changes_the_identity():
    """The hash covers the header, so an unsigned copy of a signed bundle has another hash."""
    signed = _blob("signed.fpk")
    header, files = bundle.read(signed)
    header.pop("files")
    stripped = bundle.assemble(header, list(files.items()))
    assert bundle.read(stripped)[0].get("sig", 0) == 0
    s_at = bundle.hash_at(signed, bundle.read(signed)[0])
    u_at = bundle.hash_at(stripped, bundle.read(stripped)[0])
    assert signed[s_at : s_at + 32] != stripped[u_at : u_at + 32]
