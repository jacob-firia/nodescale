# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for firmware providers.

Tests for InMemoryFirmwareProvider and FilesystemFirmwareProvider.
"""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.core.firmware.rules.bundle_transit import expand_transit
from src.core.firmware.use_cases.firmware_provider import InMemoryFirmwareProvider
import src.infrastructure.providers.firmware.firmware_provider as provider_module
from src.infrastructure.providers.firmware.firmware_provider import FilesystemFirmwareProvider


@pytest.mark.unit
class TestInMemoryFirmwareProvider:
    """Unit tests for InMemoryFirmwareProvider."""

    def test_empty_provider_has_no_versions(self) -> None:
        """Should return empty list when no versions added."""
        provider = InMemoryFirmwareProvider()

        main_versions = provider.get_available_versions("main")
        coproc_versions = provider.get_available_versions("coproc")

        assert main_versions == []
        assert coproc_versions == []

    def test_add_version_makes_it_available(self) -> None:
        """Should return added version in available versions list."""
        provider = InMemoryFirmwareProvider()

        provider.add_version("main", "1.0")

        versions = provider.get_available_versions("main")
        assert "1.0" in versions

    def test_has_firmware_returns_true_for_added_version(self) -> None:
        """Should return True for version that was added."""
        provider = InMemoryFirmwareProvider()
        provider.add_version("main", "2.1")

        result = provider.has_firmware("main", "2.1")

        assert result is True

    def test_has_firmware_returns_false_for_unknown_processor(self) -> None:
        """Should return False for processor that was never configured."""
        provider = InMemoryFirmwareProvider()
        provider.add_version("main", "1.0")

        result = provider.has_firmware("unknown_processor", "1.0")

        assert result is False

    def test_has_firmware_returns_false_for_unknown_version(self) -> None:
        """Should return False for version that was not added."""
        provider = InMemoryFirmwareProvider()
        provider.add_version("main", "1.0")

        result = provider.has_firmware("main", "2.0")

        assert result is False

    def test_remove_version_makes_it_unavailable(self) -> None:
        """Should return False for version after it was removed."""
        provider = InMemoryFirmwareProvider()
        provider.add_version("main", "1.0")
        provider.add_version("main", "1.1")

        provider.remove_version("main", "1.0")

        assert provider.has_firmware("main", "1.0") is False
        assert provider.has_firmware("main", "1.1") is True
        assert "1.0" not in provider.get_available_versions("main")
        assert "1.1" in provider.get_available_versions("main")

    def test_get_firmware_path_returns_none_for_missing_version(self) -> None:
        """Should return None when the requested version does not exist."""
        provider = InMemoryFirmwareProvider()

        assert provider.get_firmware_path("main", "9.9") is None

    def test_get_firmware_path_returns_path_for_added_version(self) -> None:
        """Should write a temp file and return its path for an added version."""
        provider = InMemoryFirmwareProvider()
        provider.add_version("main", "1.0", size_bytes=128)

        path = provider.get_firmware_path("main", "1.0")

        assert path is not None
        assert path.exists()
        assert path.stat().st_size == 128

    def test_get_firmware_path_returns_same_path_on_repeated_calls(self) -> None:
        """Should return the same cached path on subsequent calls."""
        provider = InMemoryFirmwareProvider()
        provider.add_version("main", "1.0")

        path1 = provider.get_firmware_path("main", "1.0")
        path2 = provider.get_firmware_path("main", "1.0")

        assert path1 == path2

    def test_delete_firmware_removes_temp_file(self) -> None:
        """Should clean up the temporary file when deleting a version."""
        provider = InMemoryFirmwareProvider()
        provider.add_version("main", "1.0")
        path = provider.get_firmware_path("main", "1.0")
        assert path is not None
        assert path.exists()

        provider.delete_firmware("main", "1.0")

        assert not path.exists()

    def test_get_firmware_mtime_defaults_to_now(self) -> None:
        """Should default uploaded_at to datetime.now(UTC) when not provided."""
        provider = InMemoryFirmwareProvider()
        before = datetime.now(UTC)
        provider.add_version("main", "1.0")
        after = datetime.now(UTC)

        mtime = provider.get_firmware_mtime("main", "1.0")

        assert mtime is not None
        assert mtime.tzinfo is not None
        assert before <= mtime <= after

    def test_get_firmware_mtime_uses_explicit_value(self) -> None:
        """Should return the explicit uploaded_at when provided."""
        provider = InMemoryFirmwareProvider()
        explicit = datetime(2026, 5, 6, 12, 0, 0, tzinfo=UTC)
        provider.add_version("main", "1.0", uploaded_at=explicit)

        mtime = provider.get_firmware_mtime("main", "1.0")

        assert mtime == explicit

    def test_get_firmware_mtime_returns_none_for_missing_version(self) -> None:
        """Should return None when the version does not exist."""
        provider = InMemoryFirmwareProvider()

        assert provider.get_firmware_mtime("main", "9.9") is None

    def test_get_firmware_mtime_returns_none_for_unknown_processor(self) -> None:
        """Should return None for processor that was never configured."""
        provider = InMemoryFirmwareProvider()
        provider.add_version("main", "1.0")

        assert provider.get_firmware_mtime("unknown_processor", "1.0") is None

    def test_multiple_processors_independent(self) -> None:
        """Adding versions for one processor should not affect another."""
        provider = InMemoryFirmwareProvider()

        provider.add_version("main", "1.0")
        provider.add_version("main", "1.1")
        provider.add_version("coproc", "2.0")

        main_versions = provider.get_available_versions("main")
        coproc_versions = provider.get_available_versions("coproc")

        assert "1.0" in main_versions
        assert "1.1" in main_versions
        assert "2.0" not in main_versions

        assert "2.0" in coproc_versions
        assert "1.0" not in coproc_versions
        assert "1.1" not in coproc_versions


@pytest.mark.unit
class TestFilesystemFirmwareProvider:
    """Unit tests for FilesystemFirmwareProvider."""

    def test_empty_directory_has_no_versions(self, tmp_path: Path) -> None:
        """Should return empty list for empty directory."""
        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)

        main_versions = provider.get_available_versions("main")
        coproc_versions = provider.get_available_versions("coproc")

        assert main_versions == []
        assert coproc_versions == []

    def test_parses_versions_from_filenames(self, tmp_path: Path) -> None:
        """Should correctly parse version from filename pattern."""
        (tmp_path / "main-v1_0.gbl").touch()
        (tmp_path / "main-v2_1.gbl").touch()
        (tmp_path / "coproc-v0_3.gbl").touch()

        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)

        main_versions = provider.get_available_versions("main")
        coproc_versions = provider.get_available_versions("coproc")

        assert "1.0" in main_versions
        assert "2.1" in main_versions
        assert "0.3" in coproc_versions

    def test_has_firmware_checks_file_exists(self, tmp_path: Path) -> None:
        """Should return True only if file exists."""
        (tmp_path / "main-v1_0.gbl").touch()

        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)

        assert provider.has_firmware("main", "1.0") is True
        assert provider.has_firmware("main", "2.0") is False
        assert provider.has_firmware("coproc", "1.0") is False

    def test_get_firmware_path_returns_correct_path(self, tmp_path: Path) -> None:
        """Should return correct path for existing firmware."""
        firmware_file = tmp_path / "main-v1_0.gbl"
        firmware_file.touch()

        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)

        path = provider.get_firmware_path("main", "1.0")

        assert path is not None
        assert path == firmware_file

    def test_get_firmware_path_returns_none_for_missing(self, tmp_path: Path) -> None:
        """Should return None for non-existent firmware."""
        (tmp_path / "main-v1_0.gbl").touch()

        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)

        assert provider.get_firmware_path("main", "2.0") is None
        assert provider.get_firmware_path("coproc", "1.0") is None
        assert provider.get_firmware_path("unknown", "1.0") is None

    def test_ignores_non_matching_files(self, tmp_path: Path) -> None:
        """Should ignore files that don't match the expected pattern."""
        (tmp_path / "main-v1_0.gbl").touch()
        (tmp_path / "readme.txt").touch()
        (tmp_path / "main.gbl").touch()
        (tmp_path / "main-1_0.gbl").touch()
        (tmp_path / "main-v1_0.bin").touch()
        (tmp_path / "MAIN-v2_0.gbl").touch()

        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)

        main_versions = provider.get_available_versions("main")

        assert main_versions == ["1.0"]

    def test_lists_a_registered_kind_s_images_as_their_own_kind(self, tmp_path: Path) -> None:
        """<kind>-v<major>_<minor>.bin is an image of a kind a pack registered; any other .bin is not in the library."""
        from src.core.firmware.rules.library_kinds import LIBRARY_KINDS, LibraryKind

        LIBRARY_KINDS.install([LibraryKind(name="board", fault=lambda _image: None)])
        try:
            (tmp_path / "board-v1_4.bin").touch()
            (tmp_path / "board.bin").touch()
            (tmp_path / "other-v1_4.bin").touch()
            (tmp_path / "main-v1_0.bin").touch()

            provider = FilesystemFirmwareProvider(tftp_root=tmp_path)

            assert provider.get_available_versions("board") == ["1.4"]
            assert provider.get_available_versions("other") == []
            assert provider.get_available_versions("main") == []
            assert provider.get_firmware_path("board", "1.4") == tmp_path / "board-v1_4.bin"
            assert provider.delete_firmware("board", "1.4")
            assert not (tmp_path / "board-v1_4.bin").exists()
        finally:
            LIBRARY_KINDS.reset()

    def test_ignores_directories(self, tmp_path: Path) -> None:
        """Should ignore directories even if they match the pattern."""
        (tmp_path / "main-v1_0.gbl").mkdir()
        (tmp_path / "main-v2_0.gbl").touch()

        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)

        main_versions = provider.get_available_versions("main")

        assert "1.0" not in main_versions
        assert "2.0" in main_versions

    def test_nonexistent_directory_returns_empty(self) -> None:
        """Should return empty list for non-existent directory."""
        provider = FilesystemFirmwareProvider(tftp_root=Path("/nonexistent/directory/path"))

        main_versions = provider.get_available_versions("main")

        assert main_versions == []

    def test_get_firmware_mtime_reflects_file_mtime(self, tmp_path: Path) -> None:
        """Should return a UTC datetime within seconds of when the file was written."""
        firmware_file = tmp_path / "main-v1_0.gbl"
        firmware_file.write_bytes(b"\x00" * 256)
        before = datetime.now(UTC) - timedelta(seconds=1)

        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)
        mtime = provider.get_firmware_mtime("main", "1.0")
        after = datetime.now(UTC) + timedelta(seconds=1)

        assert mtime is not None
        assert mtime.tzinfo is not None
        assert before <= mtime <= after

    def test_get_firmware_mtime_returns_none_for_missing(self, tmp_path: Path) -> None:
        """Should return None when the firmware file does not exist."""
        (tmp_path / "main-v1_0.gbl").touch()

        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)

        assert provider.get_firmware_mtime("main", "2.0") is None
        assert provider.get_firmware_mtime("coproc", "1.0") is None
        assert provider.get_firmware_mtime("unknown", "1.0") is None


def _bundle_bytes(tag: bytes = b"") -> bytes:
    """A bundle's bytes as far as its transit file cares: ones that compress."""
    return b"FPK1" + tag + b"sensor value report mesh node " * 1500


@pytest.mark.unit
class TestTransitFiles:
    """Each bundle's .fpz beside its .fpk, and none without one."""

    def test_a_bundle_gets_its_transit_file(self, tmp_path: Path) -> None:
        (tmp_path / "envsensor-0.3.0.fpk").write_bytes(_bundle_bytes())
        FilesystemFirmwareProvider(tftp_root=tmp_path).sync_transit()

        fpz = tmp_path / "envsensor-0.3.0.fpz"
        assert expand_transit(fpz.read_bytes()) == _bundle_bytes()
        assert fpz.stat().st_mode & 0o777 == 0o644
        assert not list(tmp_path.glob(".*.tmp"))

    def test_one_uploaded_again_is_rewritten(self, tmp_path: Path) -> None:
        fpk = tmp_path / "envsensor-0.3.0.fpk"
        fpk.write_bytes(_bundle_bytes(b"old"))
        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)
        provider.sync_transit()
        fpk.write_bytes(_bundle_bytes(b"new"))
        provider.sync_transit()

        assert expand_transit((tmp_path / "envsensor-0.3.0.fpz").read_bytes()) == _bundle_bytes(b"new")

    def test_one_that_saves_too_little_has_none(self, tmp_path: Path) -> None:
        (tmp_path / "envsensor-0.3.0.fpk").write_bytes(os.urandom(4000))
        (tmp_path / "envsensor-0.3.0.fpz").write_bytes(b"stale")
        FilesystemFirmwareProvider(tftp_root=tmp_path).sync_transit()

        assert not (tmp_path / "envsensor-0.3.0.fpz").exists()

    def test_a_transit_file_without_its_bundle_is_removed(self, tmp_path: Path) -> None:
        (tmp_path / "envsensor-0.3.0.fpz").write_bytes(b"orphan")
        (tmp_path / "main-v1_0.gbl").write_bytes(b"\x00" * 256)
        FilesystemFirmwareProvider(tftp_root=tmp_path).sync_transit()

        assert sorted(p.name for p in tmp_path.iterdir()) == ["main-v1_0.gbl"]

    def test_deleting_a_bundle_deletes_its_transit_file(self, tmp_path: Path) -> None:
        (tmp_path / "envsensor-0.3.0.fpk").write_bytes(_bundle_bytes())
        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)
        provider.sync_transit()

        assert provider.delete_firmware("app", "envsensor@0.3.0")
        assert list(tmp_path.iterdir()) == []

    def test_no_tftp_root_is_no_error(self) -> None:
        FilesystemFirmwareProvider(tftp_root=Path("/nonexistent/directory/path")).sync_transit()

    def test_a_stale_transit_file_is_gone_even_when_its_rewrite_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fpk = tmp_path / "envsensor-0.3.0.fpk"
        fpk.write_bytes(_bundle_bytes(b"old"))
        provider = FilesystemFirmwareProvider(tftp_root=tmp_path)
        provider.sync_transit()
        fpk.write_bytes(_bundle_bytes(b"new"))

        def no_room(bundle: bytes) -> bytes:
            raise OSError("no space left on device")

        monkeypatch.setattr(provider_module, "compress_bundle", no_room)
        provider.sync_transit()

        assert not (tmp_path / "envsensor-0.3.0.fpz").exists()
