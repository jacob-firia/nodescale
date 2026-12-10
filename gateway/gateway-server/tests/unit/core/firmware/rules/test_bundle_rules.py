# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Application bundle names and the checks the gateway makes on an upload."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import cbor2
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from src.core import signing
from src.core.firmware.constants import BUNDLE_SIG_LEN
from src.core.firmware.rules.bundle_rules import (
    BundleError,
    bundle_filename,
    bundle_id,
    parse_bundle,
    parse_bundle_filename,
    parse_bundle_id,
    sign_bundle,
)
from src.core.firmware.rules.bundle_schemas import bundle_files
from src.testing.bundles import make_bundle

pytestmark = pytest.mark.unit


def _rehash(blob: bytes) -> bytes:
    body = blob[:-32]
    return body + hashlib.sha256(body).digest()


class TestNames:
    def test_id_and_filename_round_trip(self) -> None:
        assert bundle_id("envsensor", "0.3.0") == "envsensor@0.3.0"
        assert bundle_filename("envsensor", "0.3.0") == "envsensor-0.3.0.fpk"
        assert parse_bundle_id("envsensor@0.3.0") == ("envsensor", "0.3.0")
        assert parse_bundle_filename("envsensor-0.3.0.fpk") == ("envsensor", "0.3.0")

    def test_the_first_dash_separates_a_version_that_has_dashes(self) -> None:
        assert parse_bundle_filename("env_sensor-0.3.0-rc.1.fpk") == ("env_sensor", "0.3.0-rc.1")

    @pytest.mark.parametrize(
        "name",
        [
            "envsensor.fpk",
            "-0.3.0.fpk",
            "envsensor-.fpk",
            "env sensor-1.fpk",
            "envsensor-0.3.0.gbl",
            "a" * 24 + "-1.fpk",
        ],
    )
    def test_bad_filenames(self, name: str) -> None:
        assert parse_bundle_filename(name) is None

    @pytest.mark.parametrize("value", ["envsensor", "envsensor-0.3.0", "@0.3", "env@", "env@1@2", "env@" + "1" * 16])
    def test_bad_ids(self, value: str) -> None:
        assert parse_bundle_id(value) is None


class TestParse:
    def test_a_valid_bundle(self) -> None:
        blob = make_bundle(header_extra={"trial": 120, "mpy": 6})
        header = parse_bundle(blob)
        assert header.bundle_id == "envsensor@0.3.0"
        assert header.filename == "envsensor-0.3.0.fpk"
        assert header.trial_s == 120
        assert header.mpy == 6
        assert header.sha256 == blob[-32:].hex()
        assert [path for path, _ in header.files] == ["main.py", "lib/sensor.py"]

    def test_defaults(self) -> None:
        header = parse_bundle(make_bundle())
        assert header.trial_s == 60
        assert header.mpy == 0
        assert header.pack == ""

    def test_the_pack_is_read(self) -> None:
        assert parse_bundle(make_bundle(header_extra={"pack": "demo"})).pack == "demo"

    def test_unknown_header_keys_are_ignored(self) -> None:
        assert parse_bundle(make_bundle(header_extra={"notes": "later"})).app == "envsensor"

    def test_bad_magic(self) -> None:
        with pytest.raises(BundleError, match="FPK1"):
            parse_bundle(b"GBL!" + make_bundle()[4:])

    def test_bad_hash(self) -> None:
        blob = bytearray(make_bundle())
        blob[-40] ^= 0xFF
        with pytest.raises(BundleError, match="SHA-256"):
            parse_bundle(bytes(blob))

    def test_truncated(self) -> None:
        with pytest.raises(BundleError):
            parse_bundle(make_bundle()[:-10])

    def test_sizes_must_add_up(self) -> None:
        blob = make_bundle()
        with pytest.raises(BundleError, match="add up"):
            parse_bundle(_rehash(blob[:-32] + b"extra" + blob[-32:]))

    def test_header_length_must_match_the_map(self) -> None:
        blob = make_bundle()
        (hlen,) = struct.unpack("<I", blob[4:8])
        bad = blob[:4] + struct.pack("<I", hlen + 1) + blob[8:]
        with pytest.raises(BundleError):
            parse_bundle(_rehash(bad))

    def test_header_must_be_a_map(self) -> None:
        raw = cbor2.dumps(["not", "a", "map"])
        blob = b"FPK1" + struct.pack("<I", len(raw)) + raw
        with pytest.raises(BundleError, match="map"):
            parse_bundle(blob + hashlib.sha256(blob).digest())

    @staticmethod
    def _many(n: int) -> dict[str, bytes]:
        # Long paths, as a real application's lib/nodescale_features modules are.
        files = {"main.py": b"import app_main\n"}
        for i in range(1, n):
            files[f"lib/nodescale_features/module_{i:02d}_with_a_long_name.mpy"] = b"x"
        return files

    def test_64_files_with_long_paths_are_accepted(self) -> None:
        header = parse_bundle(make_bundle(files=self._many(64)))
        assert len(header.files) == 64

    def test_65_files_are_refused(self) -> None:
        with pytest.raises(BundleError, match="at most 64"):
            parse_bundle(make_bundle(files=self._many(65)))

    def test_main_py_is_required(self) -> None:
        with pytest.raises(BundleError, match=r"main\.py"):
            parse_bundle(make_bundle(files={"app.py": b"x"}))

    @pytest.mark.parametrize(
        ("extra", "match"),
        [
            ({"app": "env-sensor"}, "application name"),
            ({"app": "x" * 24}, "application name"),
            ({"version": "1/2"}, "version"),
            ({"version": "1" * 16}, "version"),
            ({"api": -1}, "api"),
            ({"trial": 1}, "trial"),
            ({"pack": "Demo"}, "pack"),
            ({"pack": "x" * 24}, "pack"),
            ({"pack": 3}, "pack"),
        ],
    )
    def test_header_fields(self, extra: dict[str, object], match: str) -> None:
        with pytest.raises(BundleError, match=match):
            parse_bundle(make_bundle(header_extra=extra))


# The signed-bundle vectors every parser of the format shares (shared/bundle/vectors;
# its make_vectors.py says what vectors.txt's columns mean). The gateway checks
# structure and hash only: the signature is each node's to check, against its
# own site key, so the gateway serves a bundle whatever its signature.
_VECTORS = Path(__file__).resolve().parents[7] / "shared" / "bundle" / "vectors"  # the framework root
_CHECK_ERRORS = {"size": "add up", "scheme": "signature scheme", "hash": "SHA-256"}


def _vector_rows() -> list[list[str]]:
    lines = (_VECTORS / "vectors.txt").read_text().splitlines()
    return [line.split() for line in lines if line.strip() and not line.startswith("#")]


class TestSharedVectors:
    def test_the_vectors_are_there(self) -> None:
        assert len(_vector_rows()) >= 8

    @pytest.mark.parametrize("row", _vector_rows(), ids=lambda r: r[0])
    def test_each_vector_parses_as_vectors_txt_says(self, row: list[str]) -> None:
        name, check, sig = row[0], row[1], row[2]
        blob = (_VECTORS / name).read_bytes()
        if check != "ok":
            with pytest.raises(BundleError, match=_CHECK_ERRORS[check]):
                parse_bundle(blob)
            return
        header = parse_bundle(blob)
        assert header.sig == int(sig)
        assert header.bundle_id == "envsensor@0.3.0"
        at = len(blob) - 32 - (BUNDLE_SIG_LEN if header.sig else 0)
        assert header.sha256 == blob[at : at + 32].hex()


def _vector_site_key() -> ec.EllipticCurvePrivateKey:
    """The vectors' site key: make_vectors.py derives it from this text, so anyone can sign as it."""
    scalar = int.from_bytes(hashlib.sha256(b"nodescale bundle vectors: site key").digest(), "big")
    return ec.derive_private_key(scalar, ec.SECP256R1())


class TestSignBundle:
    @pytest.mark.parametrize("name", ["unsigned.fpk", "signed.fpk", "wrong-key.fpk"])
    def test_sign_bundle_makes_a_bundle_the_site_key_vouches_for(self, name: str) -> None:
        """Signing any valid vector (signed or not) gives the same files under the site key's signature."""
        key = _vector_site_key()
        blob = (_VECTORS / name).read_bytes()
        signed = sign_bundle(blob, lambda d: signing.sign_digest(key, d))
        header = parse_bundle(signed)
        assert header.sig == 1
        assert signing.verify_digest(signing.public_point(key), bytes.fromhex(header.sha256), header.signature)
        assert bundle_files(signed, header) == bundle_files(blob, parse_bundle(blob))
        assert len(signed) == len((_VECTORS / "signed.fpk").read_bytes())  # the size of the builder's signed form

    def test_sign_bundle_refuses_a_broken_bundle(self) -> None:
        with pytest.raises(BundleError):
            sign_bundle((_VECTORS / "corrupt.fpk").read_bytes(), lambda d: b"\x00" * 64)
