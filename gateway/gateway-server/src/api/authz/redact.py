# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a viewer is not shown: secrets, keys and the gateway host's network details.

A viewer reads the gateway, but never receives a secret, a key or a sensitive
detail of the gateway host's network. Operators and owners keep the full view. The cloud, web and
gateway lanes share one convention for a hidden value:

- a string becomes ``REDACTED`` (six U+2022 bullets), so the field and its type
  stay;
- a list of addresses becomes a list holding one ``REDACTED`` (an empty list
  stays empty: it hides nothing);
- a sensitive number, date-time or object becomes ``None``, never
  ``REDACTED``: the web validates those types, and a string there would break
  the whole panel;
- a value that is already ``None`` or empty stays as it is.

Each route that returns such a field asks for its user
(``user: dict[str, Any] = Depends(require_role(Role.VIEWER))``, the same one
dependency that declares its role) and, when ``should_redact(user)``, passes
its response through a small function built from these helpers. Doing it in
the route, rather than in a response hook keyed on the role, keeps the rule
next to the model it reads: the hidden fields are typed, and a new field on a
redacting model is seen by whoever adds it.

Out of scope on purpose: a node's own MAC and mesh IPv6 address. They are each
device's identity throughout the dashboard (``/nodes/{mac}``), which a
viewer is granted.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, TypeVar

from pydantic import BaseModel

from src.core.auth.roles import Role, role_of

if TYPE_CHECKING:
    from collections.abc import Mapping

#: A hidden value: six U+2022 BULLET, the same string on the cloud and the web.
REDACTED: Final = "•" * 6

ModelT = TypeVar("ModelT", bound=BaseModel)


def should_redact(user: Mapping[str, Any]) -> bool:
    """True when *user* is a viewer, who is not shown secrets or host network details."""
    return role_of(user) is Role.VIEWER


def redact_str(value: str | None) -> str | None:
    """``REDACTED`` for a value, or the value itself when it is ``None`` or empty."""
    return REDACTED if value else value


def redact_list(values: list[str]) -> list[str]:
    """``[REDACTED]`` for a non-empty list; an empty list stays empty."""
    return [REDACTED] if values else []


def redact_fields(
    model: ModelT,
    *,
    strings: tuple[str, ...] = (),
    lists: tuple[str, ...] = (),
    nulls: tuple[str, ...] = (),
) -> ModelT:
    """A copy of *model* with the named fields hidden.

    *strings* become ``REDACTED`` (``redact_str``), *lists* ``[REDACTED]``
    (``redact_list``) and *nulls* ``None``. Each name must be a field of the
    model, so a renamed field fails loudly rather than leaking quietly.
    """
    fields = type(model).model_fields
    unknown = [name for name in (*strings, *lists, *nulls) if name not in fields]
    if unknown:
        msg = f"{type(model).__name__} has no field(s) {', '.join(unknown)}"
        raise KeyError(msg)
    update: dict[str, Any] = {name: redact_str(getattr(model, name)) for name in strings}
    update.update({name: redact_list(getattr(model, name)) for name in lists})
    update.update(dict.fromkeys(nulls))
    return model.model_copy(update=update)
