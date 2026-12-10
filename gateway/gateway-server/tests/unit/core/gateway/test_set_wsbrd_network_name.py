# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the edit that sets the network name in wsbrd.conf.

The edit changes the name and nothing else, and it must be able to write any
name wsbrd ever stored: putting a stored name back is how a radio that cannot
start is recovered, and that name may hold bytes a person could not type.
"""

from __future__ import annotations

import pytest

from src.core.gateway.rules.wsbrd_conf import (
    decode_network_name_bytes,
    parse_br_info,
    parse_wsbrd_conf,
    stored_network_name_bytes,
)
from src.core.gateway.rules.wsbrd_name_edit import (
    NameEditError,
    encode_network_name,
    set_wsbrd_network_name,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("name", "encoded"),
    [
        (b"Lab-Net-4", "Lab-Net-4"),
        (b"site_1.b", "site_1.b"),
        (b"My Net", "My\\x20Net"),
        (b"a#b\\c", "a\\x23b\\x5cc"),
        (b"caf\xc3\xa9", "caf\\xc3\\xa9"),
        (b"\xff", "\\xff"),
    ],
)
def test_encode_keeps_the_safe_characters_and_escapes_the_rest(name: bytes, encoded: str) -> None:
    assert encode_network_name(name) == encoded
    assert decode_network_name_bytes(encoded) == name


@pytest.mark.parametrize(
    ("case", "before", "name", "after"),
    [
        (
            "replace the one name line",
            "network_name = Lab-Net-3\nsize = MEDIUM\n",
            b"Lab-Net-4",
            "network_name = Lab-Net-4\nsize = MEDIUM\n",
        ),
        (
            "replace every name line wsbrd reads, so an earlier one cannot win later",
            "network_name = A\nsize = SMALL\nnetwork_name = B\n",
            b"C",
            "network_name = C\nsize = SMALL\nnetwork_name = C\n",
        ),
        (
            "keep the indent, the spacing, a trailing comment and CRLF",
            "  network_name=Lab-Net-3   # set at deploy\r\nsize = MEDIUM\r\n",
            b"Lab-Net-4",
            "  network_name=Lab-Net-4   # set at deploy\r\nsize = MEDIUM\r\n",
        ),
        (
            "rewrite a name line wsbrd skips, rather than leave a second name in the file",
            "network_name = Lab Net 5  # hand edit\nsize = MEDIUM\n",
            b"Lab-Net-3",
            "network_name = Lab-Net-3  # hand edit\nsize = MEDIUM\n",
        ),
        (
            "replace a name wsbrd refuses",
            "network_name = WP\\x2\n",
            b"Lab-Net-3",
            "network_name = Lab-Net-3\n",
        ),
        (
            "append when there is no name line",
            "size = MEDIUM",
            b"Lab-Net-3",
            "size = MEDIUM\nnetwork_name = Lab-Net-3\n",
        ),
        (
            "write a name with a space as wsbrd reads it",
            "network_name = Lab-Net-3\n",
            b"My Net",
            "network_name = My\\x20Net\n",
        ),
        (
            "leave a commented name and a different key alone",
            "#network_name = OLD\nnetwork_name_x = 1\nnetwork_name = Lab-Net-3\n",
            b"Lab-Net-4",
            "#network_name = OLD\nnetwork_name_x = 1\nnetwork_name = Lab-Net-4\n",
        ),
    ],
)
def test_edit(case: str, before: str, name: bytes, after: str) -> None:
    del case
    edited = set_wsbrd_network_name(before, name)
    assert edited == after
    conf = parse_wsbrd_conf(edited)
    assert not [p for p in conf.problems if p.kind.startswith("name")]
    assert conf.network_name_text is not None
    assert decode_network_name_bytes(conf.network_name_text) == name


def test_the_size_wsbrd_reads_is_unchanged() -> None:
    before = "network_name = Lab-Net-3\nsize = l # large\n"
    edited = set_wsbrd_network_name(before, b"Lab-Net-4")
    assert parse_wsbrd_conf(edited).size == "LARGE"
    assert parse_wsbrd_conf(edited).size_text == "l"


def test_keeps_other_bytes_that_are_not_utf8() -> None:
    before = b"network_name = WP\ncertificate = caf\xe9\n".decode("utf-8", errors="surrogateescape")
    edited = set_wsbrd_network_name(before, b"Lab-Net-4")
    assert edited.encode("utf-8", errors="surrogateescape") == b"network_name = Lab-Net-4\ncertificate = caf\xe9\n"


@pytest.mark.parametrize("name", [b"", b"x" * 33, b"a\x00b"])
def test_a_name_wsbrd_cannot_hold_is_refused(name: bytes) -> None:
    with pytest.raises(NameEditError):
        set_wsbrd_network_name("network_name = WP\n", name)


def test_a_stored_name_goes_back_exactly() -> None:
    """Every byte of a stored name, escaped by br-info, comes back in wsbrd.conf."""
    br_info = "pan_id = 0x1a2b\nnetwork_name = My\\x20Net\\xff\\x2d1\n"
    stored = stored_network_name_bytes(br_info)
    assert stored == b"My Net\xff-1"
    edited = set_wsbrd_network_name("network_name = Other\n", stored)
    conf = parse_wsbrd_conf(edited)
    assert conf.network_name_text is not None
    assert decode_network_name_bytes(conf.network_name_text) == stored
    assert conf.network_name == parse_br_info(br_info)


def test_no_stored_name() -> None:
    assert stored_network_name_bytes(None) is None
    assert stored_network_name_bytes("pan_id = 0x1a2b\n") is None
    assert stored_network_name_bytes("network_name = bad\\x\n") is None
