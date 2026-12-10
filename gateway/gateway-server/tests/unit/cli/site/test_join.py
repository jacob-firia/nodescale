# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""gw-site-join prints the USB lines a secure node joins a site with, and logs neither."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519

from src.cli.site import join
from src.core import signing
from src.mesh.border_router.ot_ctl import OtCtlResponse, OtCtlUnavailableError

pytestmark = pytest.mark.unit

COPROC_LINK_H = Path(__file__).resolve().parents[6] / "firmware" / "core" / "coproc_link" / "coproc_link.h"

OWN_KEY = bytes.fromhex("00112233445566778899aabbccddeeff")


@pytest.fixture(autouse=True)
def keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The gateway's key store folder, empty: the CLI reads its site key from here."""
    folder = tmp_path / "keys"
    monkeypatch.setattr("src.api.dependencies.assertion_deps.keys_folder", lambda: folder)
    return folder


def _dataset(key: bytes) -> str:
    """An active dataset as `dataset active -x` prints it: timestamp, channel, key, name, PAN."""
    tlvs = (
        bytes([14, 8]) + bytes(7) + b"\x01"
        + bytes([0, 3, 0, 0, 20])
        + bytes([5, 16]) + key
        + bytes([3, 9]) + b"Lab-Net-1"
        + bytes([1, 2, 0x12, 0x34])
    )  # fmt: skip
    return tlvs.hex()


class _Ctl:
    socket_path = "/run/openthread/openthread-wpan0.sock"

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.closed = False

    def run_sync(self, command: str, **_: Any) -> OtCtlResponse:
        assert command == "dataset active -x"
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def close(self) -> None:
        self.closed = True


def _ok(hex_text: str) -> OtCtlResponse:
    return OtCtlResponse("dataset active -x", (hex_text,))


def _pem(tmp_path: Path, key: Any, *, public: bool = False) -> Path:
    path = tmp_path / ("pub.pem" if public else "key.pem")
    if public:
        pub = key.public_key()
        data = pub.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    else:
        data = key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    path.write_bytes(data)
    return path


def test_it_prints_both_lines_and_logs_neither(tmp_path, monkeypatch, capsys, caplog) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    dataset = _dataset(OWN_KEY)
    monkeypatch.setattr(join, "OtCtlClient", lambda _socket: _Ctl(_ok(dataset)))
    caplog.set_level(logging.DEBUG)

    assert join.main(["--site-key-file", str(_pem(tmp_path, key))]) == 0
    out, err = capsys.readouterr()
    assert f"thread join {dataset}" in out.splitlines()
    assert f"site key {signing.public_point(key).hex()}" in out.splitlines()
    assert err == ""
    assert dataset not in caplog.text
    assert OWN_KEY.hex() not in caplog.text


def test_a_public_key_file_gives_the_same_line(tmp_path) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    assert join.site_point(_pem(tmp_path, key, public=True)) == join.site_point(_pem(tmp_path, key))


def test_the_default_key_is_printed_with_a_warning(monkeypatch, capsys) -> None:
    monkeypatch.setattr(join, "OtCtlClient", lambda _socket: _Ctl(_ok(_dataset(join.DEFAULT_NETWORK_KEY))))
    assert join.main([]) == 0
    _, err = capsys.readouterr()
    assert "published default key" in err
    assert "the gateway has no site key yet" in err


@pytest.fixture
def product_key(monkeypatch: pytest.MonkeyPatch) -> bytes:
    """A product whose nodes carry a default key of their own names it in OPENTHREAD_DEV_NETWORK_KEY."""
    from src.infrastructure.config import settings

    key = bytes.fromhex("fedcba98765432100123456789abcdef")
    monkeypatch.setattr(settings, "_settings_instance", settings.Settings(OPENTHREAD_DEV_NETWORK_KEY=key.hex().upper()))
    return key


def test_a_product_s_own_default_key_is_warned_of(product_key, monkeypatch, capsys) -> None:
    monkeypatch.setattr(join, "OtCtlClient", lambda _socket: _Ctl(_ok(_dataset(product_key))))
    assert join.main([]) == 0
    assert "published default key" in capsys.readouterr().err


def test_with_a_product_s_own_default_the_framework_s_is_not_warned_of(product_key, monkeypatch, capsys) -> None:
    monkeypatch.setattr(join, "OtCtlClient", lambda _socket: _Ctl(_ok(_dataset(join.DEFAULT_NETWORK_KEY))))
    assert join.main([]) == 0
    assert "published default key" not in capsys.readouterr().err


@pytest.mark.parametrize("value", ["00112233", "zz" * 16, "00" * 17])
def test_the_default_key_setting_takes_only_16_bytes_of_hex(value) -> None:
    from pydantic import ValidationError

    from src.infrastructure.config.settings import Settings

    with pytest.raises(ValidationError, match="32 hex digits"):
        Settings(OPENTHREAD_DEV_NETWORK_KEY=value)


def test_the_default_key_setting_defaults_to_the_framework_s(monkeypatch) -> None:
    from src.infrastructure.config.settings import Settings

    monkeypatch.delenv("OPENTHREAD_DEV_NETWORK_KEY", raising=False)
    assert bytes.fromhex(Settings().OPENTHREAD_DEV_NETWORK_KEY) == join.DEFAULT_NETWORK_KEY
    assert bytes.fromhex(Settings(OPENTHREAD_DEV_NETWORK_KEY="").OPENTHREAD_DEV_NETWORK_KEY) == join.DEFAULT_NETWORK_KEY


def test_the_gateway_s_own_site_key_is_the_default(keys, monkeypatch, capsys) -> None:
    from src.core.firmware.site_key import KEY_ALGORITHMS, site_public
    from src.infrastructure.auth.key_store import KeyStore

    point, _ = site_public(KeyStore(keys, "gw", algorithms=KEY_ALGORITHMS))
    monkeypatch.setattr(join, "OtCtlClient", lambda _socket: _Ctl(_ok(_dataset(OWN_KEY))))
    assert join.main([]) == 0
    out, err = capsys.readouterr()
    assert f"site key {point.hex()}" in out.splitlines()
    assert err == ""


def test_a_key_file_overrides_the_gateway_s_own(keys, tmp_path, monkeypatch, capsys) -> None:
    from src.core.firmware.site_key import KEY_ALGORITHMS, site_public
    from src.infrastructure.auth.key_store import KeyStore

    site_public(KeyStore(keys, "gw", algorithms=KEY_ALGORITHMS))
    other = ec.generate_private_key(ec.SECP256R1())
    monkeypatch.setattr(join, "OtCtlClient", lambda _socket: _Ctl(_ok(_dataset(OWN_KEY))))
    assert join.main(["--site-key-file", str(_pem(tmp_path, other))]) == 0
    assert f"site key {signing.public_point(other).hex()}" in capsys.readouterr().out.splitlines()


def test_the_cli_never_makes_the_site_key(keys, monkeypatch) -> None:
    """The gateway makes it, so the file belongs to the gateway's user, whoever runs this."""
    monkeypatch.setattr(join, "OtCtlClient", lambda _socket: _Ctl(_ok(_dataset(OWN_KEY))))
    assert join.main([]) == 0
    assert not (keys / "site.key").exists()


def test_a_site_key_others_can_read_fails(keys, monkeypatch, capsys) -> None:
    from src.core.firmware.site_key import KEY_ALGORITHMS, site_public
    from src.infrastructure.auth.key_store import KeyStore

    site_public(KeyStore(keys, "gw", algorithms=KEY_ALGORITHMS))
    (keys / "site.key").chmod(0o644)
    monkeypatch.setattr(join, "OtCtlClient", lambda _socket: _Ctl(_ok(_dataset(OWN_KEY))))
    assert join.main([]) == 1
    assert "cannot read the gateway's site key" in capsys.readouterr().err


def test_the_default_key_is_the_firmwares() -> None:
    text = COPROC_LINK_H.read_text()
    body = re.search(r"COPROC_LINK_THREAD_DEFAULT_KEY\s*\\\s*\{([^}]*)\}", text).group(1)  # type: ignore[union-attr]
    assert bytes(int(b, 16) for b in re.findall(r"0x([0-9a-f]{2})", body)) == join.DEFAULT_NETWORK_KEY


def test_an_unreachable_daemon_fails(monkeypatch, capsys) -> None:
    ctl = _Ctl(OtCtlUnavailableError("no socket"))
    monkeypatch.setattr(join, "OtCtlClient", lambda _socket: ctl)
    assert join.main([]) == 1
    assert "cannot read the Thread network" in capsys.readouterr().err
    assert ctl.closed


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (OtCtlResponse("dataset active -x", (), "Error 23: NotFound"), "no active dataset"),
        (_ok("zz"), "not hex"),
        (_ok("00" * (join.DATASET_MAX + 1)), "a node takes 1 to 254"),
    ],
)
def test_a_dataset_a_node_cannot_take_fails(answer, message) -> None:
    with pytest.raises(join.SiteJoinError, match=message):
        join.dataset_hex(_Ctl(answer))  # type: ignore[arg-type]


def test_a_key_that_is_not_p256_fails(tmp_path) -> None:
    path = tmp_path / "ed.pem"
    path.write_bytes(
        ed25519.Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    with pytest.raises(join.SiteJoinError, match="not a P-256 key"):
        join.site_point(path)
    (tmp_path / "junk.pem").write_text("nothing")
    with pytest.raises(join.SiteJoinError, match="holds no PEM key"):
        join.site_point(tmp_path / "junk.pem")


def test_the_network_key_is_found_among_the_tlvs() -> None:
    assert join.network_key(bytes.fromhex(_dataset(OWN_KEY))) == OWN_KEY
    assert join.network_key(b"\x03\x01x") is None
