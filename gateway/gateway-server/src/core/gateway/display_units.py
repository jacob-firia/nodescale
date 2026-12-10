# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Display units a pack adds to the site's settings.

The core keeps two site-wide display units, temperature and length. A pack
whose devices report another quantity gives a unit setting for it here
(``PackRegistration.display_units``): the field name it has in the settings
answer and in the display-units write, the units it allows, the one a site
starts with, and how the pack reads and stores it. The core serves it in
``GET /api/v1/gateway/settings``, checks it and saves it in
``PUT /api/v1/gateway/display-units`` in the same transaction as its own
units, and names nothing about the quantity. The pack declares the field on
the models it gives the ``gateway_settings``, ``display_units_request`` and
``display_units_response`` response-model slots, so the OpenAPI document
names it for its product only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

#: The display units the core keeps itself; a pack's unit takes another name.
CORE_DISPLAY_UNIT_FIELDS: frozenset[str] = frozenset({"temperature_unit", "length_unit"})


@dataclass(frozen=True)
class DisplayUnitSetting:
    """One display unit a pack adds to the site's settings.

    ``load`` reads the stored unit from the settings session (``None`` when
    nothing is stored), and ``save`` stores one; the core commits after every
    ``save`` of a write. A stored unit not in ``choices`` reads as ``default``.
    """

    field: str
    choices: tuple[str, ...]
    default: str
    load: Callable[[Any], str | None]
    save: Callable[[Any, str], None]

    def __post_init__(self) -> None:
        if self.default not in self.choices:
            msg = f"display unit {self.field!r}: its default {self.default!r} is not one of {self.choices}"
            raise ValueError(msg)

    def read(self, db: Any) -> str:
        """The unit the site uses: the stored one, or the default when none or an unknown one is stored."""
        stored = self.load(db)
        return stored if stored in self.choices else self.default
