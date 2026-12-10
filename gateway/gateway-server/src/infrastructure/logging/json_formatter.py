# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""JSON-aware logging formatter for structured envelope events.

When a log record's `msg` is a dict, it is serialized via json.dumps with a
`default=str` fallback (so datetime, bytes, Decimal, dataclasses don't crash
the formatter). The serialized JSON is fed through the standard
%(asctime)s %(levelname)-8s [%(name)s] %(message)s template, so the output
remains compatible with parse_severity.lua Pattern 1.

String messages behave identically to logging.Formatter.

Every line is then cleared of API keys (``redact_secrets``): a provider that
takes its key as the ``apikey`` query parameter would otherwise have httpx's
request lines and any
exception that quotes the URL would otherwise carry it to journald and on to
the cloud's logs. Redacting the formatted line covers the message, its
arguments and a traceback alike, whichever logger wrote it.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

__all__ = ["JsonPayloadFormatter", "redact_secrets"]

# ``apikey=<key>`` in a URL, or ``"apikey": "<key>"`` in a quoted dict.
_API_KEY = re.compile(r"""(apikey["']?\s*[=:]\s*["']?)[^&\s"',}]+""", re.IGNORECASE)
REDACTED = "[REDACTED]"


def redact_secrets(text: str) -> str:
    """``text`` with the value of every ``apikey`` parameter replaced."""
    return _API_KEY.sub(r"\g<1>" + REDACTED, text)


class JsonPayloadFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        """Serialize dict `record.msg` to compact JSON; restore record afterward."""
        if isinstance(record.msg, dict):
            original_msg: Any = record.msg
            original_args = record.args
            try:
                record.msg = json.dumps(original_msg, separators=(",", ":"), default=str)
                record.args = ()
                return redact_secrets(super().format(record))
            finally:
                record.msg = original_msg
                record.args = original_args
        return redact_secrets(super().format(record))
