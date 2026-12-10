# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the one-line edit that sets the network size in wsbrd.conf.

The edit changes the size and nothing else: every other byte of the file --
line endings, indents, comments, the lines wsbrd skips -- is the operator's,
and some of it (the radio device, the certificates) the card never shows.
"""

from __future__ import annotations

import pytest

from src.core.gateway.rules.wsbrd_conf import parse_wsbrd_conf
from src.core.gateway.rules.wsbrd_size_edit import SizeEditError, set_wsbrd_size

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("case", "before", "size", "after"),
    [
        (
            "replace the one size line",
            "network_name = Lab-Net-3\nsize = MEDIUM\n",
            "LARGE",
            "network_name = Lab-Net-3\nsize = LARGE\n",
        ),
        (
            "replace every active line, so an earlier one cannot win later",
            "size = SMALL\nnetwork_name = WP\nsize = MEDIUM\n",
            "LARGE",
            "size = LARGE\nnetwork_name = WP\nsize = LARGE\n",
        ),
        (
            "insert after the network name when there is no size line",
            "uart_device = /dev/ttyACM0\nnetwork_name = WP\ndomain = NA\n",
            "SMALL",
            "uart_device = /dev/ttyACM0\nnetwork_name = WP\nsize = SMALL\ndomain = NA\n",
        ),
        (
            "insert after the last network name wsbrd reads",
            "network_name = A\nnetwork_name = B\nmode = 5\n",
            "SMALL",
            "network_name = A\nnetwork_name = B\nsize = SMALL\nmode = 5\n",
        ),
        (
            "append when there is no network name line either",
            "uart_device = /dev/ttyACM0\n",
            "MEDIUM",
            "uart_device = /dev/ttyACM0\nsize = MEDIUM\n",
        ),
        (
            "append after a last line with no newline",
            "uart_device = /dev/ttyACM0",
            "MEDIUM",
            "uart_device = /dev/ttyACM0\nsize = MEDIUM\n",
        ),
        ("an empty file", "", "LARGE", "size = LARGE\n"),
        (
            "keep the indent, the spacing and a trailing comment",
            "network_name = WP\n  size=small   # was medium until May\n",
            "LARGE",
            "network_name = WP\n  size=LARGE   # was medium until May\n",
        ),
        (
            "keep CRLF line endings",
            "network_name = WP\r\nsize = MEDIUM\r\ndomain = NA\r\n",
            "LARGE",
            "network_name = WP\r\nsize = LARGE\r\ndomain = NA\r\n",
        ),
        (
            "keep CRLF on an inserted line",
            "network_name = WP\r\ndomain = NA\r\n",
            "LARGE",
            "network_name = WP\r\nsize = LARGE\r\ndomain = NA\r\n",
        ),
        (
            "keep CR before a trailing comment",
            "network_name = WP\r\nsize = M # medium\r\n",
            "SMALL",
            "network_name = WP\r\nsize = SMALL # medium\r\n",
        ),
        (
            "leave pan_size, a commented size and a size wsbrd skips alone",
            "network_name = WP\npan_size = 3\n#size = LARGE\n# size = SMALL\nsize = Large Net\n",
            "MEDIUM",
            "network_name = WP\nsize = MEDIUM\npan_size = 3\n#size = LARGE\n# size = SMALL\nsize = Large Net\n",
        ),
        (
            "replace an abbreviated size, in any case",
            "network_name = WP\nsize = xl\n",
            "SMALL",
            "network_name = WP\nsize = SMALL\n",
        ),
        (
            "replace a size wsbrd refuses",
            "network_name = WP\nsize = HUGE\n",
            "MEDIUM",
            "network_name = WP\nsize = MEDIUM\n",
        ),
        (
            "take an abbreviated target and write its full name",
            "network_name = WP\nsize = MEDIUM\n",
            "l",
            "network_name = WP\nsize = LARGE\n",
        ),
        (
            "a tab after the key makes a different key to wsbrd; leave it",
            "network_name = WP\nsize\t= SMALL\n",
            "LARGE",
            "network_name = WP\nsize = LARGE\nsize\t= SMALL\n",
        ),
    ],
)
def test_edit(case: str, before: str, size: str, after: str) -> None:
    del case
    edited = set_wsbrd_size(before, size)
    assert edited == after
    conf = parse_wsbrd_conf(edited)
    assert conf.size == parse_wsbrd_conf(after).size


def test_keeps_bytes_that_are_not_utf8() -> None:
    before = b"network_name = caf\xe9\nsize = MEDIUM\n".decode("utf-8", errors="surrogateescape")
    edited = set_wsbrd_size(before, "LARGE")
    assert edited.encode("utf-8", errors="surrogateescape") == b"network_name = caf\xe9\nsize = LARGE\n"


def test_an_unknown_size_is_refused() -> None:
    with pytest.raises(SizeEditError):
        set_wsbrd_size("network_name = WP\n", "HUGE")


def test_the_name_wsbrd_reads_is_unchanged() -> None:
    before = "network_name = Lab\\x2dNet\nsize = SMALL # keep\n"
    edited = set_wsbrd_size(before, "LARGE")
    assert parse_wsbrd_conf(edited).network_name == "Lab-Net"
    assert parse_wsbrd_conf(edited).size == "LARGE"
