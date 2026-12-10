# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for version comparison rules."""

from src.core.system.rules.version_rules import (
    compare_versions,
    filter_valid_tags,
    is_newer_version,
    parse_semver,
    sort_versions_descending,
)


class TestParseSemver:
    def test_parses_major_minor_patch(self) -> None:
        assert parse_semver("1.2.3") == (1, 2, 3)

    def test_parses_zero_version(self) -> None:
        assert parse_semver("0.0.0") == (0, 0, 0)

    def test_parses_large_numbers(self) -> None:
        assert parse_semver("10.20.300") == (10, 20, 300)

    def test_returns_none_for_non_semver(self) -> None:
        assert parse_semver("latest") is None
        assert parse_semver("abc12345") is None
        assert parse_semver("cache-armv7") is None
        assert parse_semver("") is None

    def test_returns_none_for_partial_semver(self) -> None:
        assert parse_semver("1.2") is None
        assert parse_semver("1") is None

    def test_strips_v_prefix(self) -> None:
        assert parse_semver("v1.2.3") == (1, 2, 3)

    def test_returns_none_for_prerelease(self) -> None:
        assert parse_semver("1.2.3-beta.1") is None


class TestCompareVersions:
    def test_equal_versions(self) -> None:
        assert compare_versions("1.0.0", "1.0.0") == 0

    def test_major_greater(self) -> None:
        assert compare_versions("2.0.0", "1.0.0") > 0

    def test_major_less(self) -> None:
        assert compare_versions("1.0.0", "2.0.0") < 0

    def test_minor_greater(self) -> None:
        assert compare_versions("1.2.0", "1.1.0") > 0

    def test_patch_greater(self) -> None:
        assert compare_versions("1.0.2", "1.0.1") > 0


class TestIsNewerVersion:
    def test_newer_patch(self) -> None:
        assert is_newer_version("0.2.0", current="0.1.8") is True

    def test_same_version(self) -> None:
        assert is_newer_version("0.1.8", current="0.1.8") is False

    def test_older_version(self) -> None:
        assert is_newer_version("0.1.7", current="0.1.8") is False


class TestFilterValidTags:
    def test_filters_non_semver_tags(self) -> None:
        tags = ["0.1.8", "latest", "abc12345", "0.1.7", "cache-armv7", "0.2.0"]
        assert filter_valid_tags(tags) == ["0.1.8", "0.1.7", "0.2.0"]

    def test_empty_list(self) -> None:
        assert filter_valid_tags([]) == []

    def test_no_valid_tags(self) -> None:
        assert filter_valid_tags(["latest", "cache-armv7"]) == []


class TestSortVersionsDescending:
    def test_sorts_newest_first(self) -> None:
        versions = ["0.1.7", "0.2.0", "0.1.8", "1.0.0"]
        assert sort_versions_descending(versions) == ["1.0.0", "0.2.0", "0.1.8", "0.1.7"]

    def test_single_version(self) -> None:
        assert sort_versions_descending(["0.1.8"]) == ["0.1.8"]
