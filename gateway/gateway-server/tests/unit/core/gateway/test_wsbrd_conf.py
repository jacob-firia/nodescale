# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the wsbrd.conf and br-info parser.

The parser has to read the file exactly as wsbrd does, because the card shows
what the radio will use: a reading that is kinder or stricter than wsbrd would
report a name or size the mesh never runs. Each case below is a rule taken
from wsbrd's own source (wisun-br-linux v2.10.2).
"""

from __future__ import annotations

import pytest

from src.core.gateway.rules.wsbrd_conf import (
    UNCONFIGURED_NETWORK_NAME,
    ConfProblem,
    is_valid_network_name,
    normalize_size,
    parse_br_info,
    parse_wsbrd_conf,
)

pytestmark = pytest.mark.unit


def _conf(*lines: str) -> str:
    return "\n".join(lines) + "\n"


class TestLineRules:
    def test_reads_name_and_size(self) -> None:
        conf = parse_wsbrd_conf(_conf("network_name = Lab-Net-3", "size = MEDIUM"))
        assert conf.network_name == "Lab-Net-3"
        assert conf.size == "MEDIUM"
        assert conf.problems == ()

    def test_hash_starts_a_comment_anywhere_on_the_line(self) -> None:
        conf = parse_wsbrd_conf(_conf("# network_name = Old", "network_name = Lab-Net-3 # the site name"))
        assert conf.network_name == "Lab-Net-3"

    def test_spaces_around_the_equals_sign_are_optional(self) -> None:
        conf = parse_wsbrd_conf(_conf("network_name=Lab-Net-3", "   size   =   LARGE   "))
        assert conf.network_name == "Lab-Net-3"
        assert conf.size == "LARGE"

    def test_crlf_line_endings_work(self) -> None:
        conf = parse_wsbrd_conf("network_name = Lab-Net-3\r\nsize = SMALL\r\n")
        assert conf.network_name == "Lab-Net-3"
        assert conf.size == "SMALL"

    def test_blank_and_comment_only_lines_are_skipped(self) -> None:
        conf = parse_wsbrd_conf(_conf("", "   ", "# comment", "network_name = Lab-Net-3"))
        assert conf.network_name == "Lab-Net-3"

    def test_the_last_repeated_key_wins(self) -> None:
        conf = parse_wsbrd_conf(_conf("network_name = First", "size = SMALL", "network_name = Second", "size = LARGE"))
        assert conf.network_name == "Second"
        assert conf.size == "LARGE"

    def test_a_line_with_an_extra_word_is_skipped(self) -> None:
        """wsbrd logs "syntax error" and skips the line; it does not stop."""
        conf = parse_wsbrd_conf(_conf("network_name = Lab-Net-3", "network_name = My Net"))
        assert conf.network_name == "Lab-Net-3"
        assert conf.problems == ()

    def test_quotes_are_part_of_the_value(self) -> None:
        conf = parse_wsbrd_conf(_conf('network_name = "Lab-Net-3"'))
        assert conf.network_name == '"Lab-Net-3"'

    def test_a_tab_before_the_equals_sign_makes_another_key(self) -> None:
        """wsbrd's key ends at '=' or a space, not a tab, so the tab stays in it."""
        conf = parse_wsbrd_conf(_conf("network_name\t= Lab-Net-3"))
        assert conf.network_name is None
        assert conf.problems == (ConfProblem(kind="name_missing", text=None),)


class TestNetworkName:
    def test_escapes_are_decoded(self) -> None:
        conf = parse_wsbrd_conf(_conf(r"network_name = Lab\x2dNet\x20A"))
        assert conf.network_name == "Lab-Net A"

    def test_missing_name_is_a_problem(self) -> None:
        conf = parse_wsbrd_conf(_conf("size = MEDIUM"))
        assert conf.network_name is None
        assert conf.problems == (ConfProblem(kind="name_missing", text=None),)

    def test_an_unreadable_name_line_is_reported_with_its_text(self) -> None:
        """The skipped line leaves no name, which is why wsbrd will not start."""
        conf = parse_wsbrd_conf(_conf("network_name = Lab Net 5"))
        assert conf.network_name is None
        assert conf.network_name_text == "Lab Net 5"
        assert conf.problems == (ConfProblem(kind="name_unreadable", text="Lab Net 5"),)

    @pytest.mark.parametrize(
        "raw",
        [
            r"WP\q",  # a backslash not followed by x
            r"WP\xZZ",  # not hex
            r"WP\x00",  # a zero byte
            r"WP\x",  # nothing after \x
            r"WP\x2",  # one digit, where wsbrd reads past the end
        ],
    )
    def test_a_bad_escape_is_a_problem(self, raw: str) -> None:
        conf = parse_wsbrd_conf(_conf(f"network_name = {raw}"))
        assert conf.network_name is None
        assert conf.network_name_text == raw
        assert conf.problems == (ConfProblem(kind="name_bad_escape", text=raw),)

    def test_a_bad_escape_stops_wsbrd_even_when_a_later_line_is_good(self) -> None:
        """wsbrd applies lines in order and stops at the first value it refuses."""
        conf = parse_wsbrd_conf(_conf(r"network_name = WP\q", "network_name = Lab-Net-3"))
        assert conf.network_name == "Lab-Net-3"
        assert conf.problems == (ConfProblem(kind="name_bad_escape", text=r"WP\q"),)

    def test_32_bytes_is_the_limit(self) -> None:
        conf = parse_wsbrd_conf(_conf("network_name = " + "N" * 32))
        assert conf.network_name == "N" * 32
        assert conf.problems == ()

    def test_33_bytes_is_too_long(self) -> None:
        conf = parse_wsbrd_conf(_conf("network_name = " + "N" * 33))
        assert conf.network_name is None
        assert conf.problems == (ConfProblem(kind="name_too_long", text="N" * 33),)

    def test_the_limit_counts_decoded_bytes(self) -> None:
        raw = "N" * 31 + r"\x2d"
        assert parse_wsbrd_conf(_conf(f"network_name = {raw}")).network_name == "N" * 31 + "-"
        raw = "N" * 32 + r"\x2d"
        assert parse_wsbrd_conf(_conf(f"network_name = {raw}")).problems[0].kind == "name_too_long"

    def test_unconfigured_is_a_name_wsbrd_accepts(self) -> None:
        """The deploy placeholder starts the radio; the card treats it on its own."""
        conf = parse_wsbrd_conf(_conf(f"network_name = {UNCONFIGURED_NETWORK_NAME}"))
        assert conf.network_name == "UNCONFIGURED"
        assert conf.problems == ()


class TestSize:
    @pytest.mark.parametrize(
        ("written", "size"),
        [
            ("CERT", "CERT"),
            ("SMALL", "SMALL"),
            ("S", "SMALL"),
            ("medium", "MEDIUM"),
            ("m", "MEDIUM"),
            ("Large", "LARGE"),
            ("L", "LARGE"),
            ("XLARGE", "XLARGE"),
            ("xl", "XLARGE"),
            ("AUTO", "AUTO"),
            ("a", "AUTO"),
        ],
    )
    def test_names_abbreviations_and_any_case(self, written: str, size: str) -> None:
        conf = parse_wsbrd_conf(_conf("network_name = Lab-Net-3", f"size = {written}"))
        assert conf.size == size
        assert conf.size_text == written

    def test_missing_size_is_auto(self) -> None:
        conf = parse_wsbrd_conf(_conf("network_name = Lab-Net-3"))
        assert conf.size == "AUTO"
        assert conf.size_text is None

    def test_an_unknown_size_is_a_problem(self) -> None:
        conf = parse_wsbrd_conf(_conf("network_name = Lab-Net-3", "size = HUGE"))
        assert conf.size is None
        assert conf.size_text == "HUGE"
        assert conf.problems == (ConfProblem(kind="size_invalid", text="HUGE"),)

    def test_an_unreadable_size_line_is_ignored_and_remembered(self) -> None:
        """wsbrd skips `size = Large Net` and runs AUTO; that is not a refusal."""
        conf = parse_wsbrd_conf(_conf("network_name = Lab-Net-3", "size = Large Net"))
        assert conf.size == "AUTO"
        assert conf.ignored_size_text == "Large Net"
        assert conf.problems == ()

    def test_normalize_size_rejects_unknown_values(self) -> None:
        assert normalize_size("medium") == "MEDIUM"
        assert normalize_size("HUGE") is None
        assert normalize_size("") is None


class TestBrInfo:
    def test_decodes_the_escaped_name(self) -> None:
        text = "api_version = 0x020a00\nbsi = 1234\npan_id = 0x1a2b\nnetwork_name = Lab\\x2dNet\\x2d3\n"
        assert parse_br_info(text) == "Lab-Net-3"

    def test_an_empty_file_is_unknown(self) -> None:
        """wsbrd rewrites the file in place, so a read can catch it empty."""
        assert parse_br_info("") is None

    def test_a_missing_file_is_unknown(self) -> None:
        assert parse_br_info(None) is None

    def test_a_file_without_a_name_line_is_unknown(self) -> None:
        assert parse_br_info("api_version = 0x020a00\npan_id = 0x1a2b\n") is None

    def test_an_undecodable_name_is_unknown(self) -> None:
        assert parse_br_info("network_name = WP\\q\n") is None


class TestNameRule:
    @pytest.mark.parametrize("name", ["Lab-Net-3", "a", "site_1.mesh", "N" * 32])
    def test_accepts(self, name: str) -> None:
        assert is_valid_network_name(name)

    @pytest.mark.parametrize("name", ["", "N" * 33, "Lab Net", "WP#3", "WP\\x2d", "UNCONFIGURED", "Ünï"])
    def test_refuses(self, name: str) -> None:
        assert not is_valid_network_name(name)
