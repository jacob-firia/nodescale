# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""deploy/sign-keys: key statements made, signed, and checked by each of their rules.

    uv run --no-project --with pytest==8.4.2 --with cryptography==44.0.0 \
        python -m pytest -q firmware/python/tests/test_sign_keys.py

Every key is made for the test in pytest's temporary folder. The tool lives in deploy/ (beside
sign-release, with no .py suffix), so the tests load it by path; they sit here because this
folder is the Python lane CI runs, and the tool signs through sign.py, which these tests cover.
"""

import base64
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]  # the framework's root
TOOL = ROOT / "deploy" / "sign-keys"
TEST_KEY = HERE / "vectors" / "gbl" / "test-key.pem"
sys.path.insert(0, str(HERE.parent / "tools"))

import sign  # noqa: E402


def _load_tool():
    loader = importlib.machinery.SourceFileLoader("sign_keys", str(TOOL))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("sign_keys", loader))
    sys.modules["sign_keys"] = module  # dataclasses look their module up by name
    loader.exec_module(module)
    return module


sk = _load_tool()


class Keys:
    """Throwaway P-256 keys by name: name.pem (private) and name.pub.pem, in a temp folder."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.folder.mkdir(exist_ok=True)

    def __getitem__(self, name: str) -> Path:
        private = self.folder / f"{name}.pem"
        if not private.exists():
            key = ec.generate_private_key(ec.SECP256R1())
            private.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                                  serialization.PrivateFormat.PKCS8,
                                                  serialization.NoEncryption()))  # fmt: skip
            (self.folder / f"{name}.pub.pem").write_bytes(
                key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
            )
        return private

    def pub(self, name: str) -> Path:
        self[name]
        return self.folder / f"{name}.pub.pem"

    def pem(self, name: str) -> str:
        return self.pub(name).read_text()

    def fp(self, name: str) -> str:
        return sign.fingerprint(sign.make_signer(str(self[name])).public_key())


@pytest.fixture
def keys(tmp_path):
    return Keys(tmp_path / "keys")


def make_trust(folder: Path, keys: Keys, release, root, threshold=2, refused=(), version=None) -> Path:
    """A trust folder laid out like the tree's key folder (no version file) or a gateway's (a version)."""
    for sub in ("release", "root"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    for name in release:
        (folder / "release" / f"{name}.pub.pem").write_text(keys.pem(name))
    for name in root:
        (folder / "root" / f"{name}.pub.pem").write_text(keys.pem(name))
    (folder / "threshold").write_text(f"{threshold}\n")
    (folder / "refused.txt").write_text("# never trusted\n" + "".join(f"{fp} a reason\n" for fp in refused))
    if version is not None:
        (folder / "version").write_text(f"{version}\n")
    return folder


def write_statement(folder: Path, keys: Keys, version, release, root, threshold=2, refused=(), note="", **extra) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    doc = {
        "format": "nodescale-release-keys/1",
        "version": version,
        "release_keys": [keys.pem(n) for n in release],
        "root_keys": [keys.pem(n) for n in root],
        "threshold": threshold,
        "refused": list(refused),
        "note": note,
    }
    doc.update(extra)
    path = folder / f"{version}.json"
    path.write_text(json.dumps(doc, indent=2) + "\n")
    return path


def sign_with(path: Path, keys: Keys, *names) -> None:
    for name in names:
        sk.sign_statement(path, str(keys[name]))


ROOTS = ("r1", "r2", "r3")


@pytest.fixture
def base(tmp_path, keys):
    """The tree's baseline: release key rel, roots r1..r3, threshold 2, version 0."""
    return make_trust(tmp_path / "trust", keys, ["rel"], ROOTS)


@pytest.fixture
def stmts(tmp_path):
    return tmp_path / "statements"


def walk(base, stmts):
    return sk.walk_chain(sk.load_trust(base), stmts, log=lambda _: None)


# ---------------------------------------------------------------- the chain


def test_a_statement_two_held_roots_signed_applies(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["rel", "rel2"], ROOTS, note="add a second release key")
    sign_with(s, keys, "r1", "r2")
    final = walk(base, stmts)
    assert final.version == 1
    assert set(final.release) == {keys.fp("rel"), keys.fp("rel2")}
    assert set(final.root) == {keys.fp(n) for n in ROOTS} and final.threshold == 2


def test_no_statements_leaves_the_held_set(base, stmts, keys):
    stmts.mkdir()
    final = walk(base, stmts)
    assert final.version == 0 and set(final.release) == {keys.fp("rel")}


def test_the_chain_applies_in_order_until_a_number_is_missing(base, stmts, keys):
    sign_with(write_statement(stmts, keys, 1, ["a"], ROOTS), keys, "r1", "r2")
    sign_with(write_statement(stmts, keys, 2, ["b"], ROOTS), keys, "r2", "r3")
    sign_with(write_statement(stmts, keys, 4, ["d"], ROOTS), keys, "r1", "r3")  # 3 is missing
    final = walk(base, stmts)
    assert final.version == 2 and set(final.release) == {keys.fp("b")}


def test_the_chain_starts_at_the_held_version_plus_one(tmp_path, stmts, keys):
    held = make_trust(tmp_path / "gw", keys, ["rel"], ROOTS, version=5)
    sign_with(write_statement(stmts, keys, 1, ["a"], ROOTS), keys, "r1", "r2")  # already past
    sign_with(write_statement(stmts, keys, 6, ["f"], ROOTS), keys, "r1", "r2")
    final = walk(held, stmts)
    assert final.version == 6 and set(final.release) == {keys.fp("f")}


def test_a_statement_whose_version_skips_one_is_refused(base, stmts, keys):
    s = write_statement(stmts, keys, 2, ["a"], ROOTS)
    sign_with(s, keys, "r1", "r2")
    s.rename(stmts / "1.json")
    (stmts / "2.json.sigs").rename(stmts / "1.json.sigs")
    with pytest.raises(sk.StatementError, match="statement 1: version 2 does not follow the held version 0"):
        walk(base, stmts)


def test_one_invalid_statement_refuses_the_whole_chain(base, stmts, keys, capsys):
    sign_with(write_statement(stmts, keys, 1, ["a"], ROOTS), keys, "r1", "r2")
    sign_with(write_statement(stmts, keys, 2, ["b"], ROOTS), keys, "r1")  # one signature
    with pytest.raises(sk.StatementError, match="statement 2: 1 of the held root keys signed it; 2 must"):
        walk(base, stmts)
    assert sk.main(["verify", "--trust", str(base), "--statements", str(stmts)]) == 1
    assert "version" not in capsys.readouterr().out


def test_at_most_64_statements_apply_in_one_run(base, stmts, keys):
    for n in range(1, 67):
        sign_with(write_statement(stmts, keys, n, ["rel"], ROOTS), keys, "r1", "r2")
    assert walk(base, stmts).version == 64


# ---------------------------------------------------------------- signatures


def test_the_same_root_signing_twice_counts_once(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["a"], ROOTS)
    sign_with(s, keys, "r1")
    line = (stmts / "1.json.sigs").read_text()
    (stmts / "1.json.sigs").write_text(line + line)
    with pytest.raises(sk.StatementError, match="1 of the held root keys signed it"):
        walk(base, stmts)


def test_unknown_fingerprints_are_ignored_not_errors(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["a"], ROOTS)
    sign_with(s, keys, "stranger", "r1", "other", "r3")
    final = walk(base, stmts)
    assert final.version == 1


def test_an_unknown_key_does_not_count_toward_the_threshold(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["a"], ROOTS)
    sign_with(s, keys, "r1", "stranger", "other")
    with pytest.raises(sk.StatementError, match="1 of the held root keys"):
        walk(base, stmts)


def _line(keys, name, data):
    der = sign.make_signer(str(keys[name])).sign_digest(hashlib.sha256(data).digest())
    return f"{keys.fp(name)} {base64.b64encode(der).decode()}\n"


def test_a_held_roots_bad_signature_is_ignored_not_fatal(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["a"], ROOTS)
    data = s.read_bytes()
    other = ec.generate_private_key(ec.SECP256R1()).sign(data, ec.ECDSA(hashes.SHA256()))
    broken = (
        "# comment\n\n"
        f"{keys.fp('r1')} {base64.b64encode(other).decode()}\n"  # another key's signature
        f"{keys.fp('r2')} not-base64!!\n"
        f"{keys.fp('r3')}\n"
        f"{keys.fp('r3')} {base64.b64encode(b'not DER').decode()}\n"
    )
    sigs = stmts / "1.json.sigs"
    sigs.write_text(broken + _line(keys, "r2", data))
    with pytest.raises(sk.StatementError, match="1 of the held root keys signed it; 2 must"):
        walk(base, stmts)
    sigs.write_text(broken + _line(keys, "r2", data) + _line(keys, "r3", data))
    assert walk(base, stmts).version == 1


def test_a_signature_over_other_bytes_does_not_count(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["a"], ROOTS)
    sign_with(s, keys, "r1", "r2")
    s.write_text(s.read_text().replace('"note": ""', '"note": "changed after signing"'))
    with pytest.raises(sk.StatementError, match="0 of the held root keys"):
        walk(base, stmts)


def test_a_statement_with_no_sigs_file_is_refused(base, stmts, keys):
    write_statement(stmts, keys, 1, ["a"], ROOTS)
    with pytest.raises(sk.StatementError, match="0 of the held root keys"):
        walk(base, stmts)


def test_a_held_threshold_of_three_needs_three(tmp_path, stmts, keys):
    held = make_trust(tmp_path / "gw", keys, ["rel"], ROOTS, threshold=3, version=0)
    s = write_statement(stmts, keys, 1, ["a"], ROOTS, threshold=3)
    sign_with(s, keys, "r1", "r2")
    with pytest.raises(sk.StatementError, match="2 of the held root keys signed it; 3 must"):
        walk(held, stmts)
    sign_with(s, keys, "r3")
    assert walk(held, stmts).version == 1


def test_a_held_threshold_of_zero_is_refused(tmp_path, stmts, keys):
    # Else a statement naming only an attacker's root, signed by it, would pass as a root change.
    held = make_trust(tmp_path / "gw", keys, ["rel"], ROOTS, threshold=0, version=0)
    s = write_statement(stmts, keys, 1, ["mine"], ["x1"], threshold=1)
    sign_with(s, keys, "x1")
    with pytest.raises(sk.StatementError, match="at least 1"):
        walk(held, stmts)


def test_a_refused_held_root_does_not_count(tmp_path, stmts, keys):
    held = make_trust(tmp_path / "gw", keys, ["rel"], ROOTS, refused=[keys.fp("r1")])
    s = write_statement(stmts, keys, 1, ["a"], ["r2", "r3"])
    sign_with(s, keys, "r1", "r2")
    with pytest.raises(sk.StatementError, match="1 of the held root keys"):
        walk(held, stmts)


# ---------------------------------------------------------------- root changes


def test_a_root_change_needs_the_new_roots_too(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["rel"], ["r1", "r2", "r4"], note="replace r3 with r4")
    sign_with(s, keys, "r1", "r3")  # two old roots; of the new set only r1
    with pytest.raises(sk.StatementError, match="1 of its own root keys signed it; 2 must"):
        walk(base, stmts)
    sign_with(s, keys, "r4")
    final = walk(base, stmts)
    assert set(final.root) == {keys.fp(n) for n in ("r1", "r2", "r4")}


def test_new_roots_alone_cannot_take_over(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["mine"], ["x1", "x2", "x3"])
    sign_with(s, keys, "x1", "x2", "x3", "r1")
    with pytest.raises(sk.StatementError, match="1 of the held root keys"):
        walk(base, stmts)


def test_a_threshold_change_is_a_root_change(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["rel"], ROOTS, threshold=3)
    sign_with(s, keys, "r1", "r2")
    with pytest.raises(sk.StatementError, match="2 of its own root keys signed it; 3 must"):
        walk(base, stmts)
    sign_with(s, keys, "r3")
    assert walk(base, stmts).threshold == 3


def test_lowering_the_threshold_needs_the_old_one(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["rel"], ROOTS, threshold=1)
    sign_with(s, keys, "r1")
    with pytest.raises(sk.StatementError, match="1 of the held root keys signed it; 2 must"):
        walk(base, stmts)


def test_the_next_statement_is_checked_against_the_roots_the_last_one_made(base, stmts, keys):
    s1 = write_statement(stmts, keys, 1, ["rel"], ["r1", "r4", "r5"])
    sign_with(s1, keys, "r1", "r2", "r4", "r5")
    s2 = write_statement(stmts, keys, 2, ["rel2"], ["r1", "r4", "r5"])
    sign_with(s2, keys, "r2", "r3")  # roots the set it made does not hold
    with pytest.raises(sk.StatementError, match="statement 2: 0 of the held root keys"):
        walk(base, stmts)
    sign_with(s2, keys, "r4", "r5")
    assert walk(base, stmts).version == 2


def test_the_same_roots_in_another_order_are_not_a_change(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["rel"], ["r3", "r1", "r2"])
    sign_with(s, keys, "r1", "r2")
    assert walk(base, stmts).version == 1


# ---------------------------------------------------------------- statement fields


def _refusal(base, stmts, keys, match, **fields):
    defaults = {"version": 1, "release": ["rel"], "root": ROOTS}
    defaults.update(fields)
    s = write_statement(stmts, keys, defaults.pop("version"), defaults.pop("release"), defaults.pop("root"), **defaults)
    if s.name != "1.json":
        s.rename(stmts / "1.json")
        s = stmts / "1.json"
    # Signed line by line here: sign-keys sign refuses to sign what the rules refuse.
    data = s.read_bytes()
    (stmts / "1.json.sigs").write_text("".join(_line(keys, n, data) for n in ("r1", "r2", "r3")))
    with pytest.raises(sk.StatementError, match=match):
        walk(base, stmts)
    with pytest.raises(sk.StatementError, match=match):
        sk.sign_statement(s, str(keys["r1"]))


def test_release_keys_must_number_one_to_four(base, stmts, keys):
    _refusal(base, stmts, keys, "release_keys must list 1 to 4", release=[])
    _refusal(base, stmts, keys, "release_keys must list 1 to 4", release=["a", "b", "c", "d", "e"])


def test_four_release_keys_and_five_roots_are_allowed(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["a", "b", "c", "d"], [*ROOTS, "r4", "r5"])
    sign_with(s, keys, "r1", "r2", "r4")
    final = walk(base, stmts)
    assert len(final.release) == 4 and len(final.root) == 5


def test_root_keys_must_number_one_to_five(base, stmts, keys):
    _refusal(base, stmts, keys, "root_keys must list 1 to 5", root=[])
    _refusal(base, stmts, keys, "root_keys must list 1 to 5", root=[*ROOTS, "r4", "r5", "r6"])


def test_the_threshold_must_fit_the_root_keys(base, stmts, keys):
    _refusal(base, stmts, keys, "threshold must be a whole number from 1 to 3", threshold=4)
    _refusal(base, stmts, keys, "threshold must be a whole number from 1 to 3", threshold=0)
    _refusal(base, stmts, keys, "threshold must be", threshold="2")
    _refusal(base, stmts, keys, "threshold must be", threshold=True)


def test_the_version_must_be_a_whole_number(base, stmts, keys):
    _refusal(base, stmts, keys, "version must be a whole number", version="1")
    _refusal(base, stmts, keys, "version must be a whole number", version=0)


def _text_refusal(base, stmts, keys, match, old: bytes, new: bytes):
    """A valid statement whose text is changed (old to new) before it is signed: refused."""
    s = write_statement(stmts, keys, 1, ["rel"], ROOTS)
    data = s.read_bytes()
    assert old in data
    s.write_bytes(data.replace(old, new))
    data = s.read_bytes()
    (stmts / "1.json.sigs").write_text("".join(_line(keys, n, data) for n in ("r1", "r2", "r3")))
    with pytest.raises(sk.StatementError, match=match):
        walk(base, stmts)


def test_a_version_or_threshold_not_written_in_digits_is_refused(base, stmts, keys):
    # jq reads 1.0 and 2e0 as whole numbers; nodescale-gateway reads the text by the same rule.
    _text_refusal(base, stmts, keys, "version must be a whole number", b'"version": 1,', b'"version": 1.0,')
    _text_refusal(base, stmts, keys, "threshold must be", b'"threshold": 2,', b'"threshold": 2e0,')
    _text_refusal(base, stmts, keys, "written as whole numbers in digits", b'"version": 1,', b'"vers\\u0069on": 1,')


def test_a_version_in_digits_with_white_space_around_the_colon_applies(base, stmts, keys):
    s = write_statement(stmts, keys, 1, ["rel"], ROOTS)
    s.write_bytes(s.read_bytes().replace(b'"version": 1,', b'"version"\n :\t1 ,'))
    sign_with(s, keys, "r1", "r2")
    assert walk(base, stmts).version == 1


def _compressed(keys, name: str, of: str) -> Path:
    """<name>.pub.pem: <of>'s public key, with its point compressed (59 bytes of DER, not 91)."""
    key = serialization.load_pem_public_key(keys.pub(of).read_bytes())
    der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    point = key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.CompressedPoint)
    # The SubjectPublicKeyInfo head for P-256 (the 26 bytes before the BIT STRING's contents),
    # with its lengths cut for a 33-byte point.
    head = bytes.fromhex("3039301306072a8648ce3d020106082a8648ce3d030107032200")
    assert len(der) == 91 and len(head + point) == 59
    body = base64.encodebytes(head + point).decode()
    (keys.folder / f"{name}.pem").write_bytes(keys[of].read_bytes())  # so Keys keeps this file
    path = keys.folder / f"{name}.pub.pem"
    path.write_text(f"-----BEGIN PUBLIC KEY-----\n{body}-----END PUBLIC KEY-----\n")
    assert sk.fingerprint(serialization.load_pem_public_key(path.read_bytes())) == keys.fp(of)
    return path


def test_a_compressed_key_in_a_statement_is_refused(base, stmts, keys):
    _compressed(keys, "relc", "rel")
    _refusal(base, stmts, keys, r"release_keys\[0\] is not an uncompressed P-256 public key", release=["relc"])


def test_a_root_listed_again_compressed_is_refused(base, stmts, keys):
    # OpenSSL fingerprints the compressed form differently: the shell would count r1 twice.
    _compressed(keys, "r1c", "r1")
    _refusal(base, stmts, keys, r"root_keys\[1\] is not an uncompressed", root=["r1", "r1c", "r2"])


def test_a_compressed_key_file_is_refused(tmp_path, keys):
    path = _compressed(keys, "relc", "rel")
    assert sk.main(["fingerprint", str(path)]) == 1
    held = make_trust(tmp_path / "gw", keys, [], ROOTS)
    (held / "release" / "relc.pub.pem").write_text(path.read_text())
    with pytest.raises(sk.StatementError, match="not an uncompressed"):
        sk.load_trust(held)
    with pytest.raises(sk.StatementError, match="not an uncompressed"):
        sk.new_statement(tmp_path / "1.json", 1, [path], [keys.pub(r) for r in ROOTS], 2, [], "")


def test_the_format_must_be_exact(base, stmts, keys):
    _refusal(base, stmts, keys, "format is not", format="nodescale-release-keys/2")


def test_a_key_listed_twice_is_refused(base, stmts, keys):
    _refusal(base, stmts, keys, "root_keys lists the key .* twice", root=["r1", "r2", "r2"])


def test_a_key_on_another_curve_is_refused(base, stmts, keys):
    p384 = ec.generate_private_key(ec.SECP384R1()).public_key()
    pem = p384.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    keys.pub("p384").write_text(pem)
    _refusal(base, stmts, keys, r"release_keys\[0\] is not an ECDSA P-256 public key", release=["p384"])


def test_a_private_key_in_a_statement_is_refused(base, stmts, keys):
    private = keys["leak"].read_text()
    keys.pub("leak").write_text(private)
    _refusal(base, stmts, keys, "private key", release=["leak"])


def test_a_private_key_in_the_note_is_refused(base, stmts, keys):
    _refusal(base, stmts, keys, "private key", note=keys["leak"].read_text())


def test_a_bad_refused_entry_is_refused(base, stmts, keys):
    _refusal(base, stmts, keys, "refused must list fingerprints", refused=["abc"])
    _refusal(base, stmts, keys, "refused must list fingerprints", refused=[keys.fp("x").upper()])


def test_a_key_the_statement_refuses_makes_it_invalid(base, stmts, keys):
    _refusal(base, stmts, keys, "the release key .* is refused", release=["a", "rel"], refused=[keys.fp("rel")])
    _refusal(base, stmts, keys, "the root key .* is refused", refused=[keys.fp("r3")])


def test_a_key_the_held_set_refuses_makes_it_invalid(tmp_path, stmts, keys):
    held = make_trust(tmp_path / "gw", keys, ["rel"], ROOTS, refused=[keys.fp("bad")])
    s = write_statement(stmts, keys, 1, ["rel", "bad"], ROOTS)
    sign_with(s, keys, "r1", "r2")
    with pytest.raises(sk.StatementError, match="the release key .* is refused"):
        walk(held, stmts)


def test_refused_lists_merge(tmp_path, stmts, keys):
    held = make_trust(tmp_path / "gw", keys, ["rel"], ROOTS, refused=[keys.fp("old")])
    s = write_statement(stmts, keys, 1, ["rel2"], ROOTS, refused=[keys.fp("rel")])
    sign_with(s, keys, "r1", "r2")
    final = walk(held, stmts)
    assert final.refused == {keys.fp("old"), keys.fp("rel")}
    assert set(final.release) == {keys.fp("rel2")}


# ---------------------------------------------------------------- the commands


def test_new_then_sign_then_verify(tmp_path, base, stmts, keys, capsys):
    stmts.mkdir()
    out = stmts / "1.json"
    assert sk.main(["new", "--out", str(out), "--version", "1", "--release", str(keys.pub("rel")), str(keys.pub("b")),
                    "--root", *(str(keys.pub(n)) for n in ROOTS), "--threshold", "2",
                    "--refused", keys.fp("gone"), "--note", "add b"]) == 0  # fmt: skip
    doc = json.loads(out.read_text())
    assert doc["format"] == "nodescale-release-keys/1" and doc["version"] == 1 and doc["note"] == "add b"
    assert doc["refused"] == [keys.fp("gone")] and len(doc["release_keys"]) == 2
    assert "PRIVATE" not in out.read_text()
    for name in ("r1", "r3"):
        assert sk.main(["sign", str(out), "--key", str(keys[name])]) == 0
    sigs = (stmts / "1.json.sigs").read_text()
    for line in sigs.splitlines():
        fp, b64 = line.split()
        key = sign.make_signer(str(keys["r1" if fp == keys.fp("r1") else "r3"])).public_key()
        key.verify(base64.b64decode(b64), out.read_bytes(), ec.ECDSA(hashes.SHA256()))
    capsys.readouterr()
    assert sk.main(["verify", "--trust", str(base), "--statements", str(stmts)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert "version 1" in printed and "threshold 2" in printed and "refused 1" in printed
    assert f"release {keys.fp('b')}" in printed and f"root {keys.fp('r2')}" in printed


def test_new_refuses_a_private_key_file(tmp_path, keys):
    with pytest.raises(sk.StatementError, match="holds a private key"):
        sk.new_statement(tmp_path / "1.json", 1, [keys["rel"]], [keys.pub("r1")], 1, [], "")
    assert not (tmp_path / "1.json").exists()


def test_new_refuses_a_denylisted_key(tmp_path, keys):
    test_pub = HERE / "vectors" / "gbl" / "test-key.pub.pem"
    with pytest.raises(sk.StatementError, match="signing denylist"):
        sk.new_statement(tmp_path / "1.json", 1, [test_pub], [keys.pub("r1")], 1, [], "")


def test_new_refuses_what_the_rules_refuse(tmp_path, keys):
    with pytest.raises(sk.StatementError, match="threshold"):
        sk.new_statement(tmp_path / "1.json", 1, [keys.pub("rel")], [keys.pub("r1")], 2, [], "")
    assert not (tmp_path / "1.json").exists()


def test_new_never_overwrites_a_statement(tmp_path, keys):
    out = tmp_path / "1.json"
    sk.new_statement(out, 1, [keys.pub("rel")], [keys.pub("r1")], 1, [], "")
    before = out.read_bytes()
    with pytest.raises(sk.StatementError, match="already exists"):
        sk.new_statement(out, 1, [keys.pub("rel2")], [keys.pub("r1")], 1, [], "")
    assert out.read_bytes() == before


def test_sign_replaces_its_own_line_and_keeps_others(tmp_path, keys):
    out = tmp_path / "1.json"
    sk.new_statement(out, 1, [keys.pub("rel")], [keys.pub("r1"), keys.pub("r2")], 1, [], "")
    sigs = tmp_path / "1.json.sigs"
    sigs.write_text("# made at the ceremony\n")
    sign_with(out, keys, "r1", "r2", "r1")
    lines = sigs.read_text().splitlines()
    assert lines[0] == "# made at the ceremony"
    assert [ln.split()[0] for ln in lines[1:]] == [keys.fp("r2"), keys.fp("r1")]
    assert stat.S_IMODE(sigs.stat().st_mode) == 0o644


def test_sign_refuses_a_denylisted_key(tmp_path, keys):
    out = tmp_path / "1.json"
    sk.new_statement(out, 1, [keys.pub("rel")], [keys.pub("r1")], 1, [], "")
    with pytest.raises(sk.StatementError, match="signing denylist"):
        sk.sign_statement(out, str(TEST_KEY))
    assert not (tmp_path / "1.json.sigs").exists()


def test_sign_refuses_a_key_the_statement_refuses(tmp_path, keys):
    out = tmp_path / "1.json"
    sk.new_statement(out, 1, [keys.pub("rel")], [keys.pub("r1")], 1, [keys.fp("r2")], "")
    with pytest.raises(sk.StatementError, match="refuses the key"):
        sk.sign_statement(out, str(keys["r2"]))
    assert not (tmp_path / "1.json.sigs").exists()


def test_sign_refuses_a_signature_that_does_not_verify(tmp_path, keys, monkeypatch):
    out = tmp_path / "1.json"
    sk.new_statement(out, 1, [keys.pub("rel")], [keys.pub("r1")], 1, [], "")

    class Liar:
        def __init__(self):
            self.real = sign.make_signer(str(keys["r1"]))

        def public_key(self):
            return self.real.public_key()

        def sign_digest(self, digest):
            return self.real.sign_digest(hashlib.sha256(b"something else").digest())

    monkeypatch.setattr(sk, "make_signer", lambda spec: Liar())
    with pytest.raises(sk.StatementError, match="does not verify"):
        sk.sign_statement(out, "liar")
    assert not (tmp_path / "1.json.sigs").exists()


def test_sign_works_through_a_kms_signer(tmp_path, keys, monkeypatch):
    from test_sign_gcpkms import NAME, FakeKms

    fake = FakeKms()
    monkeypatch.setattr(sk, "make_signer", lambda spec: sign.GcpKmsSigner(spec.partition(":")[2], client=fake))
    out = tmp_path / "1.json"
    sk.new_statement(out, 1, [keys.pub("rel")], [keys.pub("r1")], 1, [], "")
    fp = sk.sign_statement(out, "gcpkms:" + NAME)
    assert fp == sign.fingerprint(fake.key.public_key())


def test_verify_reads_a_gateway_trust_folder(tmp_path, stmts, keys, capsys):
    held = make_trust(tmp_path / "gw", keys, ["rel"], ROOTS, version=3)
    sign_with(write_statement(stmts, keys, 4, ["new"], ROOTS), keys, "r2", "r3")
    assert sk.main(["verify", "--trust", str(held), "--statements", str(stmts)]) == 0
    out = capsys.readouterr().out
    assert "version 4" in out and keys.fp("new") in out


def test_verify_reads_the_trees_key_folder():
    folder = ROOT / "deploy" / "keys"
    if not (folder / "threshold").exists():
        pytest.skip("deploy/keys/ is not in this tree yet")
    final = sk.walk_chain(sk.load_trust(folder), folder / "statements", log=lambda _: None)
    assert final.version >= 0


def test_fingerprint_matches_sign_py(keys, capsys):
    assert sk.main(["fingerprint", str(keys.pub("rel"))]) == 0
    assert capsys.readouterr().out.strip() == keys.fp("rel")


def test_the_tool_is_executable_and_licensed():
    assert os.access(TOOL, os.X_OK)
    head = TOOL.read_text().splitlines()[:3]
    assert head[0] == "#!/usr/bin/env python3" and "SPDX-" + "License-Identifier: Apache-2.0" in head[2]
