# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the Docker-proxy RCP log-source adapter.

Pure tests — no network, no respx. Exercise:
  - demux_docker_log_frames against canned multiplexed-frame bytes
  - parse_docker_timestamp against canned RFC3339Nano strings
"""

from __future__ import annotations

import struct
from datetime import UTC

from src.infrastructure.rcp.docker_log_source import (
    demux_docker_log_frames,
    parse_docker_timestamp,
)

# ── helpers ───────────────────────────────────────────────────────────────────


def _frame(stream: int, payload: bytes) -> bytes:
    """Construct a Docker multiplexed-frame header + payload.

    Format: byte 0 = stream type, bytes 1-3 = zero padding,
    bytes 4-7 = big-endian uint32 payload length, then payload.
    """
    return struct.pack(">BBBBI", stream, 0, 0, 0, len(payload)) + payload


# ── demuxer tests ─────────────────────────────────────────────────────────────


def test_demux_single_stdout_frame() -> None:
    """One complete stdout frame is fully consumed and emitted."""
    buf = bytearray(_frame(1, b"hello world"))
    frames = demux_docker_log_frames(buf)
    assert frames == [(1, b"hello world")]
    assert len(buf) == 0


def test_demux_single_stderr_frame() -> None:
    """Stream type 2 (stderr) is preserved in the returned tuple."""
    buf = bytearray(_frame(2, b"oh no"))
    frames = demux_docker_log_frames(buf)
    assert frames == [(2, b"oh no")]
    assert len(buf) == 0


def test_demux_back_to_back_frames() -> None:
    """Two frames concatenated into one buffer are both consumed."""
    buf = bytearray(_frame(1, b"hello") + _frame(2, b"world"))
    frames = demux_docker_log_frames(buf)
    assert frames == [(1, b"hello"), (2, b"world")]
    assert len(buf) == 0


def test_demux_partial_header_split() -> None:
    """First 4 bytes of an 8-byte header — incomplete, buffer retained."""
    full = _frame(1, b"hello")
    buf = bytearray(full[:4])
    frames = demux_docker_log_frames(buf)
    assert frames == []
    assert bytes(buf) == full[:4]  # buffer preserved untouched

    # Feed the remaining bytes; demuxer now emits the complete frame.
    buf.extend(full[4:])
    frames = demux_docker_log_frames(buf)
    assert frames == [(1, b"hello")]
    assert len(buf) == 0


def test_demux_partial_payload_split() -> None:
    """Full header but only half the payload — incomplete, header preserved.

    Specifically: a frame declares 10 payload bytes, but only 5 arrive.
    The demuxer must return [] and keep all 13 bytes (8-byte header + 5
    bytes payload) in the buffer.
    """
    full = _frame(1, b"0123456789")
    buf = bytearray(full[: 8 + 5])  # header + 5 of 10 payload bytes
    frames = demux_docker_log_frames(buf)
    assert frames == []
    assert bytes(buf) == full[: 8 + 5]

    # Feed the remaining 5 bytes; demuxer now emits the complete frame.
    buf.extend(full[8 + 5 :])
    frames = demux_docker_log_frames(buf)
    assert frames == [(1, b"0123456789")]
    assert len(buf) == 0


def test_demux_zero_length_frame() -> None:
    """A frame with payload length 0 emits an empty-payload tuple."""
    buf = bytearray(_frame(1, b""))
    frames = demux_docker_log_frames(buf)
    assert frames == [(1, b"")]
    assert len(buf) == 0


def test_demux_incomplete_frame_at_eof() -> None:
    """When EOF arrives mid-frame the demuxer simply returns [].

    The caller treats EOF as a signal to reconnect; the partial buffer
    is discarded with the disconnected stream — no special handling
    needed inside the demuxer.
    """
    full = _frame(1, b"hello world")
    buf = bytearray(full[: 8 + 5])  # header + 5 of 11 payload bytes
    frames = demux_docker_log_frames(buf)
    assert frames == []
    # Buffer is preserved as-is; caller discards it on reconnect.
    assert len(buf) == 8 + 5


def test_demux_tty_fallback() -> None:
    """First byte not in {0,1,2} → raw TTY stream; emit buffer as stdout."""
    raw = b"raw tty output without framing\n"
    buf = bytearray(raw)
    frames = demux_docker_log_frames(buf)
    assert frames == [(1, raw)]  # 1 == _STDOUT
    assert len(buf) == 0


# ── timestamp parser tests ────────────────────────────────────────────────────


def test_parse_timestamp_with_z_suffix() -> None:
    """Docker's bare-Z form is normalised to +00:00 and parsed."""
    ts = parse_docker_timestamp("2026-05-21T13:44:28.229000000Z")
    assert ts is not None
    assert ts.year == 2026
    assert ts.month == 5
    assert ts.day == 21
    assert ts.hour == 13
    assert ts.minute == 44
    assert ts.second == 28
    assert ts.microsecond == 229000  # nanos truncated to micros
    assert ts.tzinfo == UTC


def test_parse_timestamp_with_explicit_offset() -> None:
    """Explicit timezone offset is preserved."""
    ts = parse_docker_timestamp("2026-05-21T13:44:28.500000000+00:00")
    assert ts is not None
    assert ts.microsecond == 500000
    assert ts.utcoffset() is not None
    assert ts.utcoffset().total_seconds() == 0  # type: ignore[union-attr]


def test_parse_timestamp_no_fractional_seconds() -> None:
    """Timestamps without a fractional part parse cleanly."""
    ts = parse_docker_timestamp("2026-05-21T13:44:28Z")
    assert ts is not None
    assert ts.microsecond == 0
    assert ts.second == 28


def test_parse_timestamp_malformed_returns_none() -> None:
    """Garbage input returns None — caller skips the line."""
    assert parse_docker_timestamp("not a timestamp") is None
    assert parse_docker_timestamp("") is None
    assert parse_docker_timestamp("2026-13-45T99:99:99Z") is None  # invalid date


def test_parse_timestamp_nanosecond_truncation() -> None:
    """9 fractional digits get truncated to 6 (Python max) and parsed."""
    # 123456789 ns → 123456 µs
    ts = parse_docker_timestamp("2026-05-21T00:00:00.123456789Z")
    assert ts is not None
    assert ts.microsecond == 123456
