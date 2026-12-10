# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the db-query read-only SQL guard.

The guard is the importable spec of the two pre-execution gates the db-query
catalog command's inline body enforces on the gateway: the SELECT/WITH/PRAGMA
prefix gate and the credential-column secret denylist that closes the
``SELECT api_key FROM …`` secret-read path.
"""

import json

import pytest

from src.core.observability.use_cases.db_query_guard import (
    DENYLIST_ERROR,
    PREFIX_ERROR,
    check_db_query,
)

pytestmark = pytest.mark.unit


class TestPrefixGate:
    def test_allows_a_plain_select(self) -> None:
        assert check_db_query("SELECT soc FROM twins") is None

    def test_allows_with_and_pragma(self) -> None:
        assert check_db_query("WITH x AS (SELECT 1) SELECT * FROM x") is None
        assert check_db_query("PRAGMA table_info(twins)") is None

    def test_is_case_and_whitespace_insensitive_on_prefix(self) -> None:
        # Leading whitespace + lowercase must still be recognised as a SELECT.
        assert check_db_query("   select soc from twins") is None

    def test_rejects_a_write_statement(self) -> None:
        result = check_db_query("DELETE FROM twins")
        assert result == {"error": PREFIX_ERROR}

    def test_rejects_update_and_insert(self) -> None:
        assert check_db_query("UPDATE twins SET soc = 0")["error"] == PREFIX_ERROR
        assert check_db_query("INSERT INTO twins VALUES (1)")["error"] == PREFIX_ERROR

    @pytest.mark.parametrize("bad", ["", "   ", None])
    def test_none_or_empty_input_is_rejected_by_the_prefix_gate(self, bad) -> None:
        # None-guard: a missing/empty query never slips past as "allowed".
        assert check_db_query(bad) == {"error": PREFIX_ERROR}


class TestSecretDenylist:
    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT api_key FROM provider_settings",
            "SELECT mqtt_password FROM gateway_settings",
            "SELECT password FROM users",
            "SELECT secret FROM vault",
            "SELECT token FROM sessions",
            "SELECT private_key FROM ssh_keys",
            "SELECT credential FROM store",
        ],
    )
    def test_blocks_a_credential_column_read(self, sql: str) -> None:
        assert check_db_query(sql) == {"error": DENYLIST_ERROR}

    def test_denylist_is_case_insensitive(self) -> None:
        assert check_db_query("SELECT API_KEY FROM provider_settings") == {"error": DENYLIST_ERROR}

    def test_blocks_even_when_the_column_is_qualified(self) -> None:
        # A table-qualified reference still trips the word-boundary match.
        assert check_db_query("SELECT w.api_key FROM provider_settings w") == {"error": DENYLIST_ERROR}

    def test_does_not_over_block_a_benign_column(self) -> None:
        # `soc`, `mode`, `level` are not credential columns — allowed.
        assert check_db_query("SELECT soc, mode, level FROM twins") is None

    def test_prefix_gate_wins_over_denylist_for_a_write(self) -> None:
        # A write that also names a secret column is rejected by the prefix gate
        # (the first, cheapest guard) — either way it never runs.
        assert check_db_query("DELETE FROM users WHERE api_key = 'x'") == {"error": PREFIX_ERROR}


class TestJsonSafety:
    def test_every_error_result_is_json_serialisable(self) -> None:
        for sql in ["DELETE FROM t", "SELECT api_key FROM t"]:
            result = check_db_query(sql)
            # The inline body prints json.dumps(result); it must never raise.
            assert "error" in json.loads(json.dumps(result))
