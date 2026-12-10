# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture invariant: core layer never raises ApiError.

ApiError is HTTP-aware (defined in infrastructure/errors). Core use-cases
must raise domain exceptions which are translated to HTTP responses by
infrastructure/errors/handler_registrations.
"""

import re
from pathlib import Path

APP_SRC = Path(__file__).resolve().parents[3] / "src" / "core"
PATTERN = re.compile(r"^\s*raise\s+ApiError\b")


def test_application_does_not_raise_api_error():
    offenders: list[tuple[str, int, str]] = []
    for path in APP_SRC.rglob("*.py"):
        text = path.read_text()
        for i, line in enumerate(text.splitlines(), start=1):
            if PATTERN.match(line):
                rel = path.relative_to(APP_SRC.parent.parent).as_posix()
                offenders.append((rel, i, line.strip()))
    assert not offenders, "Core layer must raise domain exceptions, not ApiError:\n  " + "\n  ".join(
        f"{r}:{ln} -> {s}" for r, ln, s in offenders
    )
