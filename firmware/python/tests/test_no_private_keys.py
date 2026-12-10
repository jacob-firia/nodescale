# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""No private key is committed except the denylisted test key and the documented dev defaults.

    uv run --no-project --with pytest==8.4.2 --with cryptography==44.0.0 \
        python -m pytest -q firmware/python/tests/test_no_private_keys.py

Every tracked file is searched for PEM private-key blocks: a `-----BEGIN ... PRIVATE KEY-----`
line, base64 lines, and the matching END line, including a block quoted line by line in C
strings. A file listed as a whole in scripts/release/dev-default-secrets.toml (an entry's path
with no `line`, and the reason the secret is public) is skipped. Any other block must be a key whose public half's
fingerprint is on tools/signing-denylist.txt; a block that does not parse as a key fails too.
A line that only mentions the BEGIN marker (an assertion, a docstring) is not a block.
"""

import base64
import binascii
import hashlib
import os
import re
import subprocess
import sys
import tomllib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))  # the framework's root
SECRETS = os.path.join(ROOT, "scripts", "release", "dev-default-secrets.toml")
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))

import sign  # noqa: E402

# A BEGIN marker that ends its segment, alone or after an opening quote (a C string, JSON).
BEGIN = re.compile(r"(?:^|[\"'\s])(-----BEGIN ([A-Z ]*)PRIVATE KEY-----)$")
END = re.compile(r"^-----END ([A-Z ]*)PRIVATE KEY-----")
BASE64 = re.compile(r"[A-Za-z0-9+/=]+")
# A PEM line escaped inside a string: "\n" or "\r\n" written out.
ESCAPED_NEWLINE = re.compile(r"\\r\\n|\\n")
# What a C string or a list of strings wraps a PEM line in.
WRAPPING = re.compile(r'^[\s"\']*(.*?)["\']?\s*[,;)]*\s*\\?$')


def _segments(text: str):
    """(line number, segment): each line, split again at written-out newlines, unwrapped."""
    for n, line in enumerate(text.splitlines(), 1):
        for seg in ESCAPED_NEWLINE.split(line):
            m = WRAPPING.match(seg)
            seg = (m.group(1) if m else seg).strip()
            if seg:
                yield n, seg


def blocks(text: str):
    """Each (line number, PEM text) of a private-key block in `text`."""
    segs = list(_segments(text))
    i = 0
    while i < len(segs):
        n, seg = segs[i]
        m = BEGIN.search(seg)
        if not m:
            i += 1
            continue
        body = []
        j = i + 1
        while j < len(segs) and not END.match(segs[j][1]) and BASE64.fullmatch(segs[j][1]):
            body.append(segs[j][1])
            j += 1
        if body and j < len(segs) and END.match(segs[j][1]):
            tail = END.match(segs[j][1]).group(0)
            yield n, "\n".join([m.group(1), *body, tail]) + "\n"
            i = j + 1
        else:
            i += 1


def key_fingerprint(pem: str) -> str:
    """The fingerprint (as sign.py computes it) of the public half of a PEM private key."""
    key = serialization.load_pem_private_key(pem.encode(), password=None)
    der = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return hashlib.sha256(der).hexdigest()


def _entries(path: str) -> list[dict]:
    with open(path, "rb") as f:
        return tomllib.load(f).get("secret", [])


def documented_defaults(path: str = SECRETS) -> set[str]:
    """Files documented as a whole. An entry with a `line` covers one line, never a key block."""
    return {e["path"] for e in _entries(path) if "line" not in e}


def documented_paths(path: str = SECRETS) -> set[str]:
    return {e["path"] for e in _entries(path)}


def scan(files: dict[str, str], skip: set[str], allowed: set[str]) -> list[str]:
    """Problems: each key block in `files` (path to text) outside `skip` not in `allowed`."""
    problems = []
    for path, text in sorted(files.items()):
        if path in skip or "PRIVATE KEY-----" not in text:
            continue
        for line, pem in blocks(text):
            try:
                fp = key_fingerprint(pem)
            except (ValueError, TypeError, binascii.Error) as e:
                problems.append(f"{path}:{line}: a private-key block that does not parse ({e})")
                continue
            if fp not in allowed:
                problems.append(f"{path}:{line}: a private key ({fp[:16]}…) that is not the denylisted test key")
    return problems


def tracked_files() -> dict[str, str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    files = {}
    for rel in out.decode().split("\0"):
        full = os.path.join(ROOT, rel)
        if not rel or os.path.islink(full) or not os.path.isfile(full):
            continue
        with open(full, "rb") as f:
            data = f.read()
        if b"PRIVATE KEY-----" in data:
            files[rel] = data.decode("utf-8", "replace")
    return files


def test_no_private_keys_but_the_test_key():
    skip = documented_defaults()
    problems = scan(tracked_files(), skip, set(sign.denylist()))
    assert not problems, "\n".join(problems)


def test_every_documented_default_exists():
    missing = [p for p in documented_paths() if not os.path.exists(os.path.join(ROOT, p))]
    assert not missing, f"dev-default-secrets.toml names files that are not there: {missing}"


# ---------------------------------------------------------------- the scan itself


def _new_key_pem() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()
    ).decode()


def _test_key_pem() -> str:
    with open(os.path.join(HERE, "vectors", "gbl", "test-key.pem")) as f:
        return f.read()


def test_a_planted_key_fails():
    files = {"firmware/core/oops.pem": _new_key_pem()}
    problems = scan(files, set(), set(sign.denylist()))
    assert len(problems) == 1 and "oops.pem:1" in problems[0]


def test_the_test_key_passes_anywhere():
    assert scan({"somewhere/else.pem": _test_key_pem()}, set(), set(sign.denylist())) == []


def test_a_key_quoted_in_c_strings_is_found():
    quoted = "\n".join(f'  "{line}\\n"' for line in _new_key_pem().splitlines())
    text = f"static const char key[] =\n{quoted};\n"
    problems = scan({"firmware/x.c": text}, set(), set(sign.denylist()))
    assert len(problems) == 1 and "firmware/x.c:2" in problems[0]


def test_a_key_escaped_on_one_line_is_found():
    escaped = "\\r\\n".join(_new_key_pem().splitlines())
    text = '{\n  "devicePrivateKey": "' + escaped + '\\r\\n",\n}\n'
    problems = scan({"firmware/x.conf": text}, set(), set(sign.denylist()))
    assert len(problems) == 1 and "firmware/x.conf:2" in problems[0]


def test_a_documented_default_is_skipped():
    assert scan({"firmware/demo.c": _new_key_pem()}, {"firmware/demo.c"}, set()) == []


def test_a_line_scoped_entry_does_not_skip_its_file(tmp_path):
    toml = tmp_path / "secrets.toml"
    toml.write_text(
        '[[secret]]\npath = "a.c"\nreason = "whole file"\n\n'
        '[[secret]]\npath = "docs/b.md"\nline = "a phrase"\nreason = "one line"\n'
    )
    assert documented_defaults(str(toml)) == {"a.c"}
    assert documented_paths(str(toml)) == {"a.c", "docs/b.md"}


# The markers built from pieces, so this file holds no text a secret scanner reads as a key.
_KEY = "PRIVATE " + "KEY-----"
_BEGIN = "-----BEGIN " + _KEY
_END = "-----END " + _KEY


def test_a_marker_in_an_assertion_is_not_a_key():
    text = f'assert "{_BEGIN}" not in pem\n'
    text += f"    # -----BEGIN EC {_KEY} appears in docs\n"
    assert list(blocks(text)) == []
    assert scan({"tests/test_x.py": text}, set(), set()) == []


def test_a_block_that_does_not_parse_fails():
    bogus = f"{_BEGIN}\n" + base64.b64encode(b"not a key").decode() + f"\n{_END}\n"
    problems = scan({"x.pem": bogus}, set(), set())
    assert len(problems) == 1 and "does not parse" in problems[0]


@pytest.mark.parametrize("path", ["firmware/python/tests/vectors/gbl/test-key.pem"])
def test_the_vectors_test_key_is_documented(path):
    assert path in documented_defaults()
