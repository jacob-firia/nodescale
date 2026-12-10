# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Where the alarm engine gets each device's alarm thresholds: the one source a pack builds.

The engine evaluates generic threshold alarms, one per alarm id of a device.
A threshold is a mapping that holds the alarm id (``alarm_id``), the channel
whose reading the alarm is measured on (``channel``), its trip and return
levels (``threshold_trip``, ``threshold_rtn``), its description
(``description``) and, optionally, the unit its levels and the channel's
readings are in (``unit``, such as ``"°C"``, ``"%RH"`` or ``"V"``). The
engine reads those keys and no others; a source may keep keys of its own
beside them. The core has no unit of its own: it records the threshold's
unit on each alarm raised on it and serves it as the alarm's
``thresholdUnit``, and a threshold with no unit is served with none. The thresholds are kept in the alarm config
cache (``AlarmConfigCache``), keyed by node and alarm id, and read for the
alarms of a board whose alarm ids index them (``AlarmBoard.threshold_rules``).
Which thresholds a device runs, where they are kept and what its channels are
called is the knowledge of the pack whose devices they are, so a pack builds
the source (``PackRegistration.alarm_thresholds``): the core calls the builder
once, when it builds the cache, with an :class:`AlarmThresholdContext`, and
the source writes each device's thresholds into the cache and keeps them
current from then on. The engine asks the source the name of a device's
channel when it names an alarm, and what it knows of a device when the
diagnostics ask.

A source whose thresholds mean more than one reading against a trip and a
return level also says how they are evaluated and shown, through the
optional methods of :class:`AlarmThresholdRules` (experimental). The engine
calls each one the source has and does the generic thing for each it has not:
it names an alarm after its channel and its cause, follows the alarm's value
on its channel's reading, records nothing beside the core's fields and adds
nothing to the alarm's detail.

A product with no source sets no thresholds: a board's alarms take their
messages from their events, and every channel takes its generic name.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence

__all__ = [
    "AlarmThresholdContext",
    "AlarmThresholdRules",
    "AlarmThresholdSource",
    "alarm_threshold_builder",
    "register_alarm_threshold_builder",
    "reset_alarm_threshold_builder",
]


@dataclass(frozen=True)
class AlarmThresholdContext:
    """What the core hands a pack's threshold source builder.

    Attributes:
        store: the Store, hydrated and seeded, whose records the source reads
            and observes.
        thresholds: the alarm config cache the source writes each device's
            thresholds into (``set_thresholds_for_node``) and clears them
            from (``clear_node``).
    """

    store: Any
    thresholds: Any


class AlarmThresholdSource(Protocol):
    """What the alarm engine asks the source a pack built."""

    def channel_name(self, node_id: str, channel: int) -> str | None:
        """The name the device gives a sensor channel, or None for its generic name.

        It may raise ``KeyError`` or ``TypeError`` on data it cannot read; the
        engine then uses the generic name.
        """
        ...

    def describe(self, node_id: str) -> Mapping[str, Any]:
        """What the source knows of the device, for the alarm diagnostics, by field name."""
        ...


class AlarmThresholdRules(Protocol):
    """How a source's thresholds are evaluated and shown: optional methods of the source (experimental).

    A source defines any of these, or none; the engine calls each one the
    source defines in place of its generic rule.
    """

    def alarm_message(
        self, causality: str, threshold: Mapping[str, Any], channel_names: Callable[[int], str | None]
    ) -> str:
        """The message of an alarm raised on ``threshold`` for ``causality``.

        ``channel_names`` names the device's channels as the engine does,
        falling back to a channel's generic name. It may raise ``KeyError`` or
        ``TypeError``; the engine then words the alarm by its id.
        """
        ...

    def alarm_value(self, threshold: Mapping[str, Any], readings: Sequence[Any]) -> Any:
        """The value an active alarm on ``threshold`` takes from the board's live readings.

        Called only when the threshold's ``channel`` is within ``readings``.
        None leaves the alarm's value as it was.
        """
        ...

    def alarm_record(self, node_id: str, threshold: Mapping[str, Any] | None) -> Mapping[str, Any]:
        """Fields recorded on an alarm when it is raised, beside the core's.

        ``threshold`` is None for an alarm with no threshold: another board's,
        or one first seen already returned to normal. The fields go into the
        alarm's record (``AlarmState.detail``) and never replace a core field.
        """
        ...

    def alarm_detail(
        self,
        threshold: Mapping[str, Any] | None,
        record: Mapping[str, Any],
        readings: Sequence[Any] | None,
    ) -> Mapping[str, Any]:
        """Fields of the alarm's detail the source computes when the detail is built.

        ``record`` is the alarm's record and ``readings`` the device's live
        readings, or None. Each field must be one the product's alarm detail
        model declares.
        """
        ...


_builder: Callable[[AlarmThresholdContext], AlarmThresholdSource] | None = None


def register_alarm_threshold_builder(
    builders: Collection[Callable[[AlarmThresholdContext], AlarmThresholdSource]],
) -> None:
    """Install the builder the composed packs declare; at most one may.

    Raises:
        ValueError: more than one pack declares one. Two sources would each
            write the same devices' thresholds, and neither can win silently.
    """
    global _builder
    if len(builders) > 1:
        raise ValueError(f"{len(builders)} packs declare an alarm threshold source; a product composes at most one")
    _builder = next(iter(builders), None)


def reset_alarm_threshold_builder() -> None:
    """Remove the installed builder, as a fresh process has none."""
    global _builder
    _builder = None


def alarm_threshold_builder() -> Callable[[AlarmThresholdContext], AlarmThresholdSource] | None:
    """The installed builder, or None when no composed pack declares one."""
    return _builder
