# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant: the read models take time from the injectable clock.

The fleet read models in ``src/core/devices/aggregate/`` decide when a polled
route may answer from memory: the fleet-aggregate token, the summary model's
staleness sweep and the view-model cache's build time all read a clock. The
read-path cost tests prove those decisions by count -- read a route, run a poll
sweep in which nothing changes, advance time by the screen's cadence, read
again, and require zero per-device builds. That proof is only deterministic if
the test controls every clock the read models read. A raw ``time.monotonic()``
keeps running in real time under a ``TestClock``, so a memo keyed on it would
hit or miss depending on how fast the machine ran the test.

Production behaviour is unchanged by routing through ``src.core.shared.clock``:
its ``SystemClock`` delegates to the same stdlib calls.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_SRC = Path(__file__).resolve().parents[3] / "src"
READ_MODEL_DIR = REPO_SRC / "core" / "devices" / "aggregate"

pytestmark = pytest.mark.unit

# Any direct read of the host's clock. A reference passed as a default
# argument (``monotonic=time.monotonic``) is as much a read as a call.
RAW_CLOCK = re.compile(
    r"\btime\.(monotonic|time|perf_counter|monotonic_ns|time_ns)\b"
    r"|\bdatetime\.(now|utcnow|today)\b"
    r"|\bdate\.today\b"
)


def _read_model_modules() -> list[Path]:
    modules = sorted(p for p in READ_MODEL_DIR.glob("*.py") if p.name != "__init__.py")
    assert modules, f"no read-model modules found under {READ_MODEL_DIR}"
    return modules


def test_read_models_never_read_the_host_clock_directly() -> None:
    offenders: list[str] = []
    for path in _read_model_modules():
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            code = line.split("#", 1)[0]
            if RAW_CLOCK.search(code):
                offenders.append(f"{path.relative_to(REPO_SRC)}:{lineno}: {line.strip()}")

    assert not offenders, (
        "Read models take time from src.core.shared.clock so the read-path cost "
        "tests can drive it; a host clock read cannot be advanced by a TestClock, "
        "which makes a memo's hit or miss depend on how fast the test ran. "
        "Use `from src.core.shared import clock` and `clock.monotonic()` / "
        "`clock.now()`. Found:\n  " + "\n  ".join(offenders)
    )


def test_the_guard_recognises_a_host_clock_read() -> None:
    """The pattern must match the forms it exists to forbid, or it guards nothing."""
    for line in (
        "monotonic: Callable[[], float] = time.monotonic,",
        "ts_now = now if now is not None else datetime.now(UTC)",
        "started = time.time()",
    ):
        assert RAW_CLOCK.search(line), line
    for line in (
        "monotonic: Callable[[], float] = clock.monotonic,",
        "ts_now = now if now is not None else clock.now()",
    ):
        assert not RAW_CLOCK.search(line), line
