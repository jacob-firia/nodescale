# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""tools/wisun_credentials.py takes an owner's Wi-SUN chain and refuses the public demo chain.

    uv run --no-project --with pytest==8.4.2 python -m pytest -q firmware/python/tests/test_wisun_credentials.py

Each test makes its own throwaway chain with tools/test_wisun_chain.sh (openssl) in pytest's
tmp_path, which pytest removes. The demo chain is read as the tool reads it, from the SDK
(SISDK_DIR, or a project a build has generated); with no SDK here, a second throwaway chain
stands in for it, and only the test that the real chain is found is skipped.
"""

import base64
import os
import re
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, TOOLS)

import wisun_credentials as wc  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("openssl") is None, reason="needs openssl")


def _make_chain(folder):
    subprocess.run(["bash", os.path.join(TOOLS, "test_wisun_chain.sh"), str(folder)], check=True)
    return folder


def _real_demo():
    try:
        return wc.demo_blocks()
    except wc.CredentialError:
        return None


@pytest.fixture
def chain(tmp_path):
    return _make_chain(tmp_path / "creds")


@pytest.fixture(autouse=True)
def demo(tmp_path, monkeypatch):
    """The demo chain's blocks; with no SDK here, a stand-in chain's, which the tool then reads."""
    blocks = _real_demo()
    if blocks is None:
        folder = _make_chain(tmp_path / "stand-in")
        text = "".join((folder / n).read_text() for n in ("device.key", "device.pem", "ca.pem"))
        blocks = wc.pem_blocks(text)
        monkeypatch.setattr(wc, "demo_blocks", lambda *a, **k: blocks)
    return blocks


def _demo_pem(label_index: int) -> str:
    label, der = wc.demo_blocks()[label_index]
    b64 = base64.b64encode(der).decode()
    body = "\n".join(b64[i : i + 64] for i in range(0, len(b64), 64))
    return f"-----BEGIN {label}-----\n{body}\n-----END {label}-----\n"


@pytest.mark.skipif(_real_demo() is None, reason="needs the SDK: set SISDK_DIR, or build wp2_fg25_app")
def test_the_demo_chain_is_found_in_the_wisun_configurations() -> None:
    labels = sorted(label for label, _ in wc.demo_blocks())
    assert labels == ["CERTIFICATE", "CERTIFICATE", "PRIVATE KEY"]


def test_an_owner_chain_compiles(chain, tmp_path) -> None:
    out = tmp_path / "creds.c"
    assert wc.main(["generate", str(chain), "--out", str(out)]) == 0
    text = out.read_text()
    for symbol in ("wisun_owner_ca_certificate", "wisun_owner_device_certificate", "wisun_owner_device_private_key"):
        assert f"const uint8_t {symbol}[] =" in text
    # Each array is one C string, CRLF between PEM lines, as the node's PEM parser takes it.
    ca = re.search(r"wisun_owner_ca_certificate\[\] =\n(.*?);", text, re.S).group(1)
    joined = "".join(re.findall(r'"([^"]*)"', ca)).replace("\\r\\n", "\r\n")
    assert joined == "\r\n".join(line for line in (chain / "ca.pem").read_text().splitlines() if line)
    assert joined.startswith("-----BEGIN CERTIFICATE-----\r\n")
    assert joined.endswith("-----END CERTIFICATE-----")


def test_it_compiles_with_the_host_compiler(chain, tmp_path) -> None:
    cc = shutil.which("cc", path="/usr/bin") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler")
    out = tmp_path / "creds.c"
    wc.main(["generate", str(chain), "--out", str(out)])
    subprocess.run([cc, "-std=c11", "-Wall", "-Werror", "-c", str(out), "-o", str(tmp_path / "creds.o")], check=True)


@pytest.mark.parametrize(("name", "index"), [("ca.pem", 0), ("device.pem", 1), ("device.key", 2)])
def test_any_demo_block_is_refused(chain, name, index) -> None:
    blocks = wc.demo_blocks()
    # Put the demo block of the kind this file holds in its place.
    want = {"ca.pem": "CERTIFICATE", "device.pem": "CERTIFICATE", "device.key": "PRIVATE KEY"}[name]
    i = [k for k, (label, _) in enumerate(blocks) if label == want][0 if name != "device.pem" else -1]
    (chain / name).write_text(_demo_pem(i))
    with pytest.raises(wc.CredentialError, match="demonstration chain"):
        wc.read_credentials(str(chain), blocks)


def test_a_missing_file_is_refused(chain) -> None:
    (chain / "device.key").unlink()
    with pytest.raises(wc.CredentialError, match="device.key is missing"):
        wc.read_credentials(str(chain), wc.demo_blocks())


def test_a_missing_folder_is_refused(tmp_path) -> None:
    assert wc.main(["generate", str(tmp_path / "none"), "--out", str(tmp_path / "x.c")]) == 1


def test_the_wrong_kind_of_block_is_refused(chain) -> None:
    (chain / "device.key").write_text((chain / "ca.pem").read_text())
    with pytest.raises(wc.CredentialError, match="exactly one PRIVATE KEY or EC PRIVATE KEY"):
        wc.read_credentials(str(chain), wc.demo_blocks())


def test_two_blocks_in_one_file_are_refused(chain) -> None:
    (chain / "ca.pem").write_text((chain / "ca.pem").read_text() + (chain / "device.pem").read_text())
    with pytest.raises(wc.CredentialError, match="exactly one CERTIFICATE"):
        wc.read_credentials(str(chain), wc.demo_blocks())


def test_a_file_longer_than_the_node_reads_is_refused(chain) -> None:
    big = base64.b64encode(os.urandom(1800)).decode()
    body = "\n".join(big[i : i + 64] for i in range(0, len(big), 64))
    (chain / "ca.pem").write_text(f"-----BEGIN CERTIFICATE-----\n{body}\n-----END CERTIFICATE-----\n")
    with pytest.raises(wc.CredentialError, match="2047 at most"):
        wc.read_credentials(str(chain), wc.demo_blocks())
