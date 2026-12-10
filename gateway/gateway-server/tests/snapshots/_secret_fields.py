# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Find response properties that look like secrets, in an OpenAPI document.

A response is readable by every role its route allows, viewers included, so
no response may carry a password, a token or a key. This walks the schemas
that a response reaches (following ``$ref``s, so a model used both ways is
checked in its output form) and leaves request-only schemas alone: a login
body or a settings save must carry a password.

- A property is suspect when its name matches ``SECRET_NAME``, ignoring case.
- A presence flag passes: a property named ``*_set`` (``*Set`` in the camel-case
  wire form) whose type is boolean, such as ``passwordSet``. It is exempt by its
  type, not by its name alone.
- Anything else is an ``ALLOWED`` entry, each with the reason it is not a secret.
  A product passes its own entries for its packs' schemas as ``extra_allowed``.
"""

from __future__ import annotations

import re
from typing import Any

SECRET_NAME = re.compile(r"password|secret|token|private_?key|api_?key", re.IGNORECASE)
PRESENCE_FLAG = re.compile(r"(_set|Set)$")

# (schema, property) -> why the property is not a credential. A new entry needs its reason.
ALLOWED: dict[tuple[str, str], str] = {
    ("NodeLogRecord", "token"): (
        "the id of the node's tokenized log format (GET /api/v1/nodes/{id}/log), not a credential"
    ),
    ("NewAgentKey", "token"): "a person's agent key, shown once in the response that makes or rotates it",
}


def _ref_name(ref: str) -> str:
    return ref.rsplit("/", 1)[-1]


def _response_roots(spec: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [
        (f"{method.upper()} {path} {status}", media["schema"])
        for path, operations in spec.get("paths", {}).items()
        for method, operation in operations.items()
        if isinstance(operation, dict)
        for status, response in operation.get("responses", {}).items()
        for media in response.get("content", {}).values()
        if "schema" in media
    ]


def secret_fields(spec: dict[str, Any], extra_allowed: dict[tuple[str, str], str] | None = None) -> list[str]:
    """Every suspect response property, as ``"<schema>.<property>"``, sorted."""
    allowed = {**ALLOWED, **(extra_allowed or {})}
    components: dict[str, Any] = spec.get("components", {}).get("schemas", {})
    found: set[str] = set()
    seen: set[int] = set()

    def walk(schema: Any, owner: str) -> None:
        if not isinstance(schema, dict) or id(schema) in seen:
            return
        seen.add(id(schema))
        if "$ref" in schema:
            name = _ref_name(schema["$ref"])
            walk(components.get(name), name)
            return
        for prop, sub in schema.get("properties", {}).items():
            if SECRET_NAME.search(prop) and not _passes(owner, prop, sub, components, allowed):
                found.add(f"{owner}.{prop}")
            walk(sub, owner)
        for key in ("items", "additionalProperties", "not"):
            walk(schema.get(key), owner)
        for key in ("allOf", "anyOf", "oneOf", "prefixItems"):
            for sub in schema.get(key, []):
                walk(sub, owner)

    for where, root in _response_roots(spec):
        walk(root, where)
    return sorted(found)


def _passes(
    owner: str, prop: str, schema: Any, components: dict[str, Any], allowed: dict[tuple[str, str], str]
) -> bool:
    if (owner, prop) in allowed:
        return True
    return bool(PRESENCE_FLAG.search(prop)) and _is_boolean(schema, components)


def _is_boolean(schema: Any, components: dict[str, Any]) -> bool:
    if not isinstance(schema, dict):
        return False
    if "$ref" in schema:
        return _is_boolean(components.get(_ref_name(schema["$ref"])), components)
    return schema.get("type") == "boolean"
