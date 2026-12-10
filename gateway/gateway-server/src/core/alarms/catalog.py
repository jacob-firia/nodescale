# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pack-contributed alarm catalog registry — the per-feature-set alarm vocab seam.

The alarm *engine* (classification, formatting, severity, the synthetic
offline rule, enrichment) stays core in ``alarm_domain``; the per-feature-set
alarm *vocabulary* — the id→type maps, id→message maps, per-bit severities and
firmware-enum counts for each sensor board — lives here as registered
**catalog entries**. The core registers no board of its own; each pack
contributes its boards' catalogs (``PackRegistration.alarm_catalogs``), so the
engine gains a device kind's alarm vocabulary without an edit to core.

This module is the sibling of ``core/devices/aggregate/kind_registration.py``
(the validated device-kind seam): a generic registry mechanism.

Contract (provisional, no stability guarantee until proven across
several packs):

* **Additive-only evolution.** New ``AlarmCatalogEntry`` fields are always
  optional with a default; a registered catalog may grow ids but never repurpose
  an existing id's type/message. New feature sets register; they never mutate a
  registered one (last ``register`` for a feature set wins — a pack owns its own
  boards, not another pack's).
* **Namespaced escape hatch.** A board whose behaviour does not fit the
  standardized id→type / id→message shape carries non-standard data under
  ``ext``, keyed by a ``"<pack>.<capability>"`` namespace (the ``hue.activate_scene``
  pattern) — a path that isn't a redesign when a future board doesn't fit the
  initial field set.
* **Graceful degradation, not fail-loud, at *render* time.** A lookup for an
  unregistered feature set (a "catalog-less" product, or a board whose pack the
  product leaves out) returns ``None`` — never ``KeyError`` — so the engine degrades to its
  core defaults (``high_temperature`` / a generic message) rather than crashing.
  Fail-loud is for missing *code* (an import that isn't there); a missing catalog
  *entry* at render time is field-shaped and degrades visibly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from src.core.alarms.boards import AlarmBoard

__all__ = [
    "DEFAULT_ALARM_CATALOG",
    "AlarmCatalog",
    "AlarmCatalogEntry",
    "register_alarm_catalogs",
    "reset_alarm_catalogs",
]


# =============================================================================
# Registry
# =============================================================================


@dataclass(frozen=True)
class AlarmCatalogEntry:
    """One feature set's contribution to the alarm engine's vocabulary.

    Attributes:
        feature_set: The mesh feature-set name (``"envsns"``, …)
            the alarm event's ``feature_set`` discriminator carries.
        type_map: alarm id → ``AlarmType`` value. A missing id falls back to
            ``default_type``.
        messages: alarm id → human-readable label. A missing id yields no label
            (``message_for`` returns ``None``); the engine's ``format_*`` helper
            renders its own board-specific fallback.
        default_type: the ``AlarmType`` value for an alarm id not in ``type_map``,
            or ``None`` to signal "no default — let the engine's terminal default
            apply" (a board whose other ids classify through the generic path).
        count: the firmware alarm-slot count for this board (enum-derived where a
            firmware enum exists), or ``None`` when the board has no fixed count.
        label: the board's name in a fallback alarm label (``"<label> alarm
            <id>"``) for an id with no message; the feature-set name when
            ``None``.
        ext: namespaced escape hatch (``"<pack>.<capability>"`` keys) for a
            board whose data does not fit the standardized fields.
        board: the board's codec (:class:`~src.core.alarms.boards.AlarmBoard`),
            when its alarms need more than a scan of its ``count`` slots.
        severities: alarm id → tier (``critical``, ``warning`` or ``info``),
            from the alarm block of the set's spec (``learned_alarms.bit_tiers``).
            An id with none classifies by its type.
    """

    feature_set: str
    type_map: Mapping[int, str] = field(default_factory=dict)
    messages: Mapping[int, str] = field(default_factory=dict)
    default_type: str | None = None
    count: int | None = None
    ext: Mapping[str, Any] = field(default_factory=dict)
    label: str | None = None
    board: AlarmBoard | None = None
    severities: Mapping[int, str] = field(default_factory=dict)


class AlarmCatalog:
    """Registry of per-feature-set :class:`AlarmCatalogEntry` contributions.

    Lookups degrade gracefully: an unregistered feature set (a product without the pack that owns it,
    or a board whose pack the product leaves out) returns ``None`` from every lookup rather
    than raising, so the alarm engine falls back to its core defaults.
    """

    def __init__(self) -> None:
        self._entries: dict[str, AlarmCatalogEntry] = {}

    def register(self, entry: AlarmCatalogEntry) -> None:
        """Register (or replace) one feature set's catalog. Last write wins."""
        self._entries[entry.feature_set] = entry

    def entry_for(self, feature_set: str) -> AlarmCatalogEntry | None:
        """Return the registered entry for a feature set, or ``None``."""
        return self._entries.get(feature_set)

    def feature_sets(self) -> tuple[str, ...]:
        """Return the registered feature-set names in registration order."""
        return tuple(self._entries)

    def type_for(self, feature_set: str, alarm_id: int) -> str | None:
        """Resolve an alarm's ``AlarmType`` value from its board's catalog.

        Returns the id's mapped type, else the board's ``default_type``, else
        ``None`` — never raises for an unregistered feature set or unmapped id.
        """
        entry = self._entries.get(feature_set)
        if entry is None:
            return None
        if alarm_id in entry.type_map:
            return entry.type_map[alarm_id]
        return entry.default_type

    def message_for(self, feature_set: str, alarm_id: int) -> str | None:
        """Resolve an alarm's human-readable label, or ``None`` if unmapped.

        A ``None`` return (unregistered board or unmapped id) is the engine's
        cue to render its board-specific fallback label.
        """
        entry = self._entries.get(feature_set)
        if entry is None:
            return None
        return entry.messages.get(alarm_id)

    def severity_for(self, feature_set: str, alarm_id: int) -> str | None:
        """Resolve an alarm's tier from its board's catalog, or ``None`` when it gives none."""
        entry = self._entries.get(feature_set)
        if entry is None:
            return None
        return entry.severities.get(alarm_id)

    def count_for(self, feature_set: str) -> int | None:
        """Return a board's firmware alarm-slot count, or ``None``."""
        entry = self._entries.get(feature_set)
        return entry.count if entry is not None else None

    def ext_for(self, feature_set: str, key: str) -> Any | None:
        """Read a namespaced escape-hatch value for a board, or ``None``."""
        entry = self._entries.get(feature_set)
        if entry is None:
            return None
        return entry.ext.get(key)


#: The engine's registry: the boards the composed packs declare. ``alarm_domain``
#: consults it so its pure classification and formatting helpers stay callable
#: without a composition step (unit tests, tools).
DEFAULT_ALARM_CATALOG = AlarmCatalog()


def register_alarm_catalogs(entries: Iterable[AlarmCatalogEntry]) -> None:
    """Add the alarm catalogs a pack declares (``PackRegistration.alarm_catalogs``).

    A board already registered may be declared again only exactly as it is. A
    new board joins in declaration order; the alarm engine scans its ``count``
    alarm slots like any board it has no code for.

    Raises:
        ValueError: an entry differs from the one registered for its feature set.
    """
    for entry in entries:
        known = DEFAULT_ALARM_CATALOG.entry_for(entry.feature_set)
        if known == entry:
            continue
        if known is not None:
            raise ValueError(
                f"the alarm catalog of {entry.feature_set!r} is declared differently from the registered one"
            )
        DEFAULT_ALARM_CATALOG.register(entry)


def reset_alarm_catalogs() -> None:
    """Empty the engine's registry, as a fresh process has it."""
    DEFAULT_ALARM_CATALOG._entries = {}
