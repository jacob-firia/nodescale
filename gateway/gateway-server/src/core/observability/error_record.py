# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""ErrorRecord — the observability event shape.

Pure data type owned by the domain layer so that ports in
``src/core/observability/`` can name it without reaching into
infrastructure. Concrete adapters in ``src/infrastructure/errors/``
construct and persist these records.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.core.observability.severity import Severity


@dataclass(slots=True)
class ErrorRecord:
    """A single recorded error event.

    It lives in the domain layer so ``src/core/observability/ports.py`` can
    name it without depending on infrastructure.
    """

    timestamp: float
    error_code: str
    severity: Severity
    component: str
    message: str
    request_id: str = ""
    traceback_lines: list[str] = field(default_factory=list)
    context: dict[str, Any] = field(default_factory=dict)
