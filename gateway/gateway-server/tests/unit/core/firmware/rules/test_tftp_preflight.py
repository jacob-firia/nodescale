# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the TFTP writability preflight probe."""

import os
from pathlib import Path

import pytest

from src.core.firmware.rules.tftp_preflight import probe_tftp_writable


def test_writable_dir_returns_true_none(tmp_path: Path) -> None:
    """A writable directory probes clean."""
    writable, err = probe_tftp_writable(tmp_path)
    assert writable is True
    assert err is None
    # The probe file is cleaned up.
    assert not (tmp_path / ".gateway_write_probe").exists()


def test_missing_dir_under_writable_parent_is_created(tmp_path: Path) -> None:
    """A missing tftp_root under a writable parent is created and probes clean."""
    target = tmp_path / "srv" / "tftp"
    assert not target.exists()
    writable, err = probe_tftp_writable(target)
    assert writable is True
    assert err is None
    assert target.is_dir()


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root bypasses directory write permissions, so the probe always succeeds",
)
def test_readonly_dir_returns_false_with_message(tmp_path: Path) -> None:
    """A non-writable directory probes False with an error message."""
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o500)  # owner r-x, no write
    try:
        writable, err = probe_tftp_writable(ro)
        assert writable is False
        assert err is not None
        assert err != ""
    finally:
        ro.chmod(0o700)  # restore so pytest can clean up tmp_path
