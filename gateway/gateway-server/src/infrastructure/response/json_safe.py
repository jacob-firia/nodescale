# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""JSON-safe coercion for raw device values at the API serialization boundary.

The mesh codec decodes ``BYTE_STRING`` properties (a trace or image blob, say)
to raw Python ``bytes`` (see ``src/mesh/codec.py``). Pydantic v2 cannot serialize
raw ``bytes`` to JSON — it attempts a UTF-8 decode and raises ``UnicodeDecodeError``
on any non-UTF-8 byte, returning HTTP 500 from endpoints that expose reported
values (``/advanced/values``, ``/event-log``).

This converts ``bytes``/``bytearray`` to base64 strings so any binary property
value serializes cleanly. base64 matches the sibling ``pagination`` cursor codec.

Call this at every endpoint that serializes raw feature-set property values — a
new ``BYTE_STRING`` property surfaced through a different response path would
otherwise hit the same HTTP 500.
"""

import base64
from typing import Any

__all__ = ["json_safe_value"]


def json_safe_value(value: Any) -> Any:
    """Return a JSON-serializable form of ``value``.

    ``bytes``/``bytearray`` become base64 strings; ``dict``/``list``/``tuple``
    are walked recursively (so a property mapping or array value is covered).
    Every other value is returned unchanged.
    """
    if isinstance(value, bytes | bytearray):
        return base64.b64encode(value).decode("ascii")
    if isinstance(value, dict):
        return {k: json_safe_value(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [json_safe_value(v) for v in value]
    return value
