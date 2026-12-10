# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §5: one path for ingestion via DeviceRegistry.ingest.

device_registry.ingest must only be called from the poll ingest port,
``PollIngest`` in src/core/devices/use_cases/poll_ingest.py, which the mesh
transport calls once per poll. Any other caller would create a parallel
ingestion path, which §5 forbids.
"""

from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"

PATTERN = "device_registry.ingest"

# Only the poll ingest port may call ingest.
CANONICAL = "src/core/devices/use_cases/poll_ingest.py"
ALLOWED = {CANONICAL}


def test_only_the_poll_ingest_port_calls_ingest() -> None:
    """device_registry.ingest must only be called from the poll ingest port."""
    callsites: list[str] = []
    for path in REPO_SRC.rglob("*.py"):
        text = path.read_text()
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if PATTERN in stripped:
                rel = "src/" + path.relative_to(REPO_SRC).as_posix()
                callsites.append(rel)
                break
    unique = sorted(set(callsites))
    unexpected = [c for c in unique if c not in ALLOWED]
    assert not unexpected, (
        "Architecture Invariant §5 violation: device_registry.ingest must only "
        f"be called from the poll ingest port ({CANONICAL}). Unexpected "
        f"callers: {unexpected}"
    )
    # Also verify the allowed site actually does call it — a missing canonical
    # callsite is just as bad as an extra one (means ingestion is broken).
    assert CANONICAL in unique, (
        f"device_registry.ingest is no longer called from {CANONICAL}: "
        "the poll ingest port is missing or moved. "
        "If the callsite legitimately moved, update CANONICAL."
    )
