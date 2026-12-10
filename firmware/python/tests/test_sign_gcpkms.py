# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""sign.py's gcpkms signer, against a fake Cloud KMS client that signs with a throwaway key.

    uv run --no-project --with pytest==8.4.2 --with cryptography==44.0.0 \
        python -m pytest -q firmware/python/tests/test_sign_gcpkms.py

No test reaches the network or imports google.cloud.kms: each passes the signer a fake client
that answers get_public_key and asymmetric_sign the way Cloud KMS does, with a knob per field
the signer must check.
"""

import hashlib
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(os.path.dirname(HERE), "tools")
sys.path.insert(0, TOOLS)

import sign  # noqa: E402

NAME = "projects/demo-project/locations/global/keyRings/release/cryptoKeys/manifest/cryptoKeyVersions/1"


class FakeKms:
    """Cloud KMS's two calls, signing with a key made for the test. Each attribute named
    like a response field, when set, replaces what that field would be."""

    def __init__(self, curve=None):
        self.key = ec.generate_private_key(curve or ec.SECP256R1())
        self.algorithm = "EC_SIGN_P256_SHA256"
        self.overrides = {}
        self.requests = []

    def _pem(self):
        return self.key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        ).decode()

    def get_public_key(self, request):
        self.requests.append(("get_public_key", request))
        pem = self._pem()
        fields = {
            "name": request["name"],
            "pem": pem,
            "pem_crc32c": sign.crc32c(pem.encode()),
            # The real client returns an enum member; its name is what the signer compares.
            "algorithm": SimpleNamespace(name=self.algorithm),
        }
        fields.update(self.overrides.get("get_public_key", {}))
        return SimpleNamespace(**fields)

    def asymmetric_sign(self, request):
        self.requests.append(("asymmetric_sign", request))
        digest = request["digest"]["sha256"]
        der = self.key.sign(digest, ec.ECDSA(utils.Prehashed(hashes.SHA256())))
        fields = {
            "name": request["name"],
            "signature": der,
            "signature_crc32c": sign.crc32c(der),
            "verified_digest_crc32c": request.get("digest_crc32c") == sign.crc32c(digest),
        }
        fields.update(self.overrides.get("asymmetric_sign", {}))
        return SimpleNamespace(**fields)


def _signer(fake=None):
    fake = fake or FakeKms()
    return sign.GcpKmsSigner(NAME, client=fake), fake


def test_crc32c_matches_the_castagnoli_check_value():
    # RFC 3720's check value for CRC32C over "123456789".
    assert sign.crc32c(b"123456789") == 0xE3069283
    assert sign.crc32c(b"") == 0


def test_the_kms_signer_signs_digests_its_public_key_verifies():
    signer, fake = _signer()
    message = b"a release manifest's exact bytes"
    der = signer.sign_digest(hashlib.sha256(message).digest())
    signer.public_key().verify(der, message, ec.ECDSA(hashes.SHA256()))
    assert sign.fingerprint(signer.public_key()) == sign.fingerprint(fake.key.public_key())
    [request] = [r for n, r in fake.requests if n == "asymmetric_sign"]
    assert request["name"] == NAME
    assert request["digest_crc32c"] == sign.crc32c(hashlib.sha256(message).digest())


def test_the_public_key_is_asked_for_once():
    signer, fake = _signer()
    signer.public_key()
    signer.public_key()
    assert [n for n, _ in fake.requests] == ["get_public_key"]


def test_the_kms_signer_works_through_sign_release(tmp_path, monkeypatch):
    import importlib.machinery
    import importlib.util

    path = Path(HERE).parents[2] / "deploy" / "sign-release"
    loader = importlib.machinery.SourceFileLoader("sign_release", str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("sign_release", loader))
    loader.exec_module(module)
    fake = FakeKms()
    monkeypatch.setattr(module, "make_signer", lambda spec: sign.GcpKmsSigner(spec.partition(":")[2], client=fake))
    manifest = tmp_path / "manifest.json"
    manifest.write_bytes(b'{"format": "gateway-release-bundle/1"}\n')
    fp = module.sign_release(manifest, "gcpkms:" + NAME, "production", tmp_path / "manifest.json.sig")
    assert fp == sign.fingerprint(fake.key.public_key())
    fake.key.public_key().verify((tmp_path / "manifest.json.sig").read_bytes(), manifest.read_bytes(),
                                 ec.ECDSA(hashes.SHA256()))  # fmt: skip


@pytest.mark.parametrize("algorithm", ["EC_SIGN_P384_SHA384", "EC_SIGN_SECP256K1_SHA256", "RSA_SIGN_PSS_2048_SHA256"])
def test_a_key_of_another_algorithm_is_refused(algorithm):
    signer, fake = _signer()
    fake.algorithm = algorithm
    with pytest.raises(sign.SignError, match=f"is a {algorithm} key"):
        signer.public_key()


def test_a_p384_key_behind_a_p256_label_is_refused():
    signer, _ = _signer(FakeKms(ec.SECP384R1()))
    with pytest.raises(sign.SignError, match="not an ECDSA P-256 key"):
        signer.public_key()


def test_a_public_key_that_fails_its_crc_is_refused():
    signer, fake = _signer()
    fake.overrides["get_public_key"] = {"pem_crc32c": 12345}
    with pytest.raises(sign.SignError, match="public key .* fails its CRC32C"):
        signer.public_key()


def test_a_public_key_with_no_crc_is_refused():
    signer, fake = _signer()
    fake.overrides["get_public_key"] = {"pem_crc32c": None}
    with pytest.raises(sign.SignError, match="fails its CRC32C"):
        signer.public_key()


def test_a_public_key_for_another_key_version_is_refused():
    signer, fake = _signer()
    fake.overrides["get_public_key"] = {"name": NAME[:-1] + "2"}
    with pytest.raises(sign.SignError, match="answered for"):
        signer.public_key()


def test_a_public_key_answer_that_names_no_key_version_is_refused():
    signer, fake = _signer()
    fake.overrides["get_public_key"] = {"name": ""}
    with pytest.raises(sign.SignError, match="answered for no key version"):
        signer.public_key()


def test_a_digest_kms_did_not_verify_is_refused():
    signer, fake = _signer()
    fake.overrides["asymmetric_sign"] = {"verified_digest_crc32c": False}
    with pytest.raises(sign.SignError, match="digest arrived intact"):
        signer.sign_digest(hashlib.sha256(b"x").digest())


def test_a_signature_that_fails_its_crc_is_refused():
    signer, fake = _signer()
    fake.overrides["asymmetric_sign"] = {"signature_crc32c": 1}
    with pytest.raises(sign.SignError, match="signature .* fails its CRC32C"):
        signer.sign_digest(hashlib.sha256(b"x").digest())


def test_a_signature_damaged_in_transit_is_refused():
    signer, fake = _signer()
    der = fake.key.sign(b"x", ec.ECDSA(hashes.SHA256()))
    damaged = bytes([der[0]]) + bytes([der[1] ^ 1]) + der[2:]
    fake.overrides["asymmetric_sign"] = {"signature": damaged, "signature_crc32c": sign.crc32c(der)}
    with pytest.raises(sign.SignError, match="fails its CRC32C"):
        signer.sign_digest(hashlib.sha256(b"x").digest())


def test_a_signature_from_another_key_version_is_refused():
    signer, fake = _signer()
    fake.overrides["asymmetric_sign"] = {"name": NAME[:-1] + "2"}
    with pytest.raises(sign.SignError, match="signed with"):
        signer.sign_digest(hashlib.sha256(b"x").digest())


def test_only_a_sha256_digest_is_sent():
    signer, fake = _signer()
    with pytest.raises(sign.SignError, match="32 bytes"):
        signer.sign_digest(b"not a digest")
    assert fake.requests == []


def test_a_failing_call_is_a_sign_error():
    class Down(FakeKms):
        def asymmetric_sign(self, request):
            raise RuntimeError("503 the service is unavailable")

    signer, _ = _signer(Down())
    with pytest.raises(sign.SignError, match="asymmetric_sign .* failed: 503"):
        signer.sign_digest(hashlib.sha256(b"x").digest())


def test_without_the_library_the_signer_names_the_requirements_file(monkeypatch):
    # None in sys.modules makes the import fail, installed or not.
    monkeypatch.setitem(sys.modules, "google.cloud.kms", None)
    with pytest.raises(sign.SignError, match="pip install --require-hashes -r deploy/release/requirements-kms.txt"):
        sign.make_signer("gcpkms:" + NAME)
    assert (Path(HERE).parents[2] / sign.KMS_REQUIREMENTS).is_file()


def test_make_signer_hands_a_key_version_name_to_the_kms_signer(monkeypatch):
    made = []
    monkeypatch.setattr(sign, "GcpKmsSigner", lambda name: made.append(name) or "signer")
    assert sign.make_signer("gcpkms:" + NAME) == "signer"
    domain_scoped = NAME.replace("demo-project", "example.com:demo-project")
    sign.make_signer("gcpkms:" + domain_scoped)
    assert made == [NAME, domain_scoped]


@pytest.mark.parametrize(
    "name",
    [
        "",
        "projects/p",
        NAME.rsplit("/", 2)[0],  # a key, not a key version
        NAME + "/",
        NAME + "/extra",
        "/" + NAME,
        NAME.replace("cryptoKeyVersions/1", "cryptoKeyVersions/latest"),
        NAME.replace("cryptoKeyVersions/1", "cryptoKeyVersions/0"),
        NAME.replace("keyRings/release", "keyRings/"),
        NAME.replace("keyRings/release", "keyRings/a b"),
        NAME.replace("keyRings/release", "keyRings/.."),
        NAME.replace("locations/global", "locations/GLOBAL"),
        NAME.replace("cryptoKeys", "keys"),
        " " + NAME,
        NAME + "\n",
    ],
)
def test_a_bad_resource_name_is_refused_before_anything_is_imported(name, monkeypatch):
    monkeypatch.setitem(sys.modules, "google.cloud.kms", None)
    with pytest.raises(sign.SignError, match="is not a Cloud KMS key version"):
        sign.make_signer("gcpkms:" + name)

