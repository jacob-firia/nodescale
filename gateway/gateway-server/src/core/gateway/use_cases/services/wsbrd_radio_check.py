# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Judge whether wsbrd came up on the size, or the network name, it was given.

Docker's start returns as soon as the process runs, so a start that succeeded
says nothing about the mesh. wsbrd checks its config, opens the radio (the
RCP) and only then registers on D-Bus, so the running size it reports there
is the proof that it came up with the file it was given. With a good config
that takes 0.07-0.5 s on a gateway.

Every second, up to 45 s:

- **exited or dead** -- wsbrd stopped and Docker is not restarting it: fail now.
- **restarting, or a higher RestartCount than just after the start** -- wsbrd
  died and Docker's ``unless-stopped`` policy brought it back: it refuses the
  config and will keep dying, so fail now rather than wait out the clock. (A
  start or restart through the API resets the count to 0, so the count read
  just after the call is the baseline.)
- **running, D-Bus reports a different size** -- it came up on something
  other than the file it was given: fail now.
- **running, D-Bus reports the size** -- pass once the container's StartedAt
  has stayed the same for 5 s, so a wsbrd that dies a moment after
  registering is not taken for a good start. A StartedAt that moves (someone
  restarted it from outside) starts the 5 s over rather than failing: the
  radio is still being judged on the same file.
- **running, no D-Bus yet** -- keep waiting. A radio whose RCP never answers
  stays here, which is why only the 45 s limit catches it.

The inspection being unreadable for a moment (a docker-proxy hiccup) is not a
verdict either; it only matters if it lasts until the limit.

A start on a new network name is judged by ``check_radio_runs_name``, which
works the same way with a longer limit and window; its docstring says how
it differs.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Optional

from src.core.gateway.rules.wsbrd_conf import normalize_size
from src.core.shared.clock import monotonic, sleep

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from src.core.gateway.ports import RadioInspection, RunningWisunValues, WsbrdRadioPort

log = logging.getLogger(__name__)

#: How long wsbrd gets to come up on the new size.
CHECK_TIMEOUT_S = 45.0

#: How often the container and D-Bus are read.
CHECK_INTERVAL_S = 1.0

#: How long the container must keep the same StartedAt with the right size.
STABLE_FOR_S = 5.0

RadioCheckOutcome = Literal[
    "ready",
    "exited",
    "crash_loop",
    "wrong_size",
    "no_dbus",
    "not_running",
    "unreadable",
]


@dataclass(frozen=True)
class RadioCheck:
    """What the check found.

    Attributes:
        outcome: ``ready`` when wsbrd came up on the size; otherwise why not.
            ``no_dbus`` is the timeout with wsbrd running but never on D-Bus
            (the RCP did not answer); ``not_running`` the timeout with the
            container in some other state; ``unreadable`` the timeout with
            the container's state unreadable throughout the last reads.
        running_size: The size D-Bus last reported, if any.
        exit_code: The container's exit code when it stopped or crashed.
        restart_count: The container's RestartCount at the last read.
    """

    outcome: RadioCheckOutcome
    running_size: Optional[str] = None
    exit_code: Optional[int] = None
    restart_count: Optional[int] = None

    @property
    def ok(self) -> bool:
        """True when wsbrd came up on the size."""
        return self.outcome == "ready"


async def check_radio_comes_up(
    radio: WsbrdRadioPort,
    read_running: Callable[[], Awaitable[Optional[RunningWisunValues]]],
    size: str,
    *,
    timeout_s: float = CHECK_TIMEOUT_S,
    interval_s: float = CHECK_INTERVAL_S,
    stable_for_s: float = STABLE_FOR_S,
) -> RadioCheck:
    """Wait for wsbrd to run on ``size``, or say why it did not.

    Call it right after the start or restart returns: the first read is the
    RestartCount baseline.

    Args:
        radio: The wsbrd container.
        read_running: wsbrd's D-Bus name and size, None while it is not on D-Bus.
        size: The size wsbrd was given (wsbrd's name for it).
    """
    started = monotonic()
    baseline: Optional[int] = None
    stable_started_at: Optional[str] = None
    stable_since = 0.0
    last: Optional[RadioInspection] = None
    last_size: Optional[str] = None

    while True:
        inspection = await radio.inspect()
        if inspection is not None:
            last = inspection
            if baseline is None:
                baseline = inspection.restart_count
            verdict = _stopped_or_looping(inspection, baseline)
            if verdict is not None:
                return verdict
            if inspection.status == "running":
                running = await read_running()
                last_size = normalize_size(running.size) if running is not None and running.size else None
                if last_size is not None and last_size != size:
                    return RadioCheck("wrong_size", running_size=last_size, restart_count=inspection.restart_count)
                if last_size == size:
                    if inspection.started_at != stable_started_at:
                        stable_started_at = inspection.started_at
                        stable_since = monotonic()
                    if monotonic() - stable_since >= stable_for_s:
                        return RadioCheck("ready", running_size=last_size, restart_count=inspection.restart_count)
                else:
                    stable_started_at = None
        if monotonic() - started >= timeout_s:
            return _timed_out(last, last_size)
        await sleep(interval_s)


def _stopped_or_looping(inspection: RadioInspection, baseline: int) -> Optional[RadioCheck]:
    """A verdict that needs no more waiting, or None."""
    if inspection.status in {"exited", "dead"}:
        return RadioCheck("exited", exit_code=inspection.exit_code, restart_count=inspection.restart_count)
    if inspection.restarting or inspection.restart_count > baseline:
        return RadioCheck("crash_loop", exit_code=inspection.exit_code, restart_count=inspection.restart_count)
    return None


def _timed_out(last: Optional[RadioInspection], last_size: Optional[str]) -> RadioCheck:
    if last is None:
        return RadioCheck("unreadable")
    if last.status == "running":
        if last_size is not None:
            # The right size, but StartedAt kept moving: something keeps restarting it.
            return RadioCheck("crash_loop", running_size=last_size, restart_count=last.restart_count)
        return RadioCheck("no_dbus", restart_count=last.restart_count)
    return RadioCheck("not_running", restart_count=last.restart_count)


# ── A start on a new network name ──────────────────────────────────────────

#: How long wsbrd gets to come up on a new network name. Longer than for a
#: size: after a rename the RCP is reset and every key is made afresh.
NAME_CHECK_TIMEOUT_S = 90.0

#: How long it must run the name, without a restart, to pass.
NAME_STABLE_FOR_S = 30.0

NameCheckOutcome = Literal[
    "ready",
    "unconfirmed",
    "exited",
    "crash_loop",
    "wrong_name",
    "no_dbus",
    "not_running",
    "unreadable",
]


@dataclass(frozen=True)
class NameCheck:
    """What the name check found.

    Attributes:
        outcome: ``ready`` when wsbrd runs the name; ``unconfirmed`` when it
            runs and stays up with the name saved, but D-Bus never confirmed
            it (or the reverse); otherwise why it failed, as for ``RadioCheck``
            plus ``wrong_name``, D-Bus reporting another name.
        running_name: The name D-Bus last reported, if any.
        exit_code: The container's exit code when it stopped or crashed.
        restart_count: The container's RestartCount at the last read.
    """

    outcome: NameCheckOutcome
    running_name: Optional[str] = None
    exit_code: Optional[int] = None
    restart_count: Optional[int] = None

    @property
    def ok(self) -> bool:
        """True when wsbrd is confirmed to run the name."""
        return self.outcome == "ready"

    @property
    def runs_name(self) -> bool:
        """True when wsbrd runs the name, confirmed or not: nothing to undo."""
        return self.outcome in {"ready", "unconfirmed"}


async def check_radio_runs_name(
    radio: WsbrdRadioPort,
    read_running: Callable[[], Awaitable[Optional[RunningWisunValues]]],
    read_stored: Callable[[], Awaitable[Optional[str]]],
    name: str,
    *,
    timeout_s: float = NAME_CHECK_TIMEOUT_S,
    interval_s: float = CHECK_INTERVAL_S,
    stable_for_s: float = NAME_STABLE_FOR_S,
) -> NameCheck:
    """Wait for wsbrd to run network ``name``, or say why it did not.

    Call it right after the start returns. wsbrd checks the name in its
    storage before anything else, and exits at once when it is another
    network's; Docker's ``unless-stopped`` policy then restarts it over and
    over. So, every second, up to 90 s:

    - **exited or dead** -- fail now.
    - **restarting, or RestartCount above 0** -- it died at least once since
      the start (a start through the API resets the count): fail now.
    - **D-Bus reports another name** -- fail now.
    - **D-Bus reports the name and br-info holds it** -- pass once StartedAt
      has stayed the same for 30 s. An outside start moves StartedAt and
      starts the 30 s over.

    At the limit, a wsbrd that is running with RestartCount 0 and shows the
    name in one place but not both is ``unconfirmed``: D-Bus silent with the
    name saved in br-info means wsbrd passed its name check and is up, and
    devices may already be joining it, so the caller must not undo it.

    Args:
        radio: The wsbrd container.
        read_running: wsbrd's D-Bus name and size, None while it is not on D-Bus.
        read_stored: The network name in wsbrd's br-info, None when it holds none.
        name: The name wsbrd was given.
    """
    started = monotonic()
    stable_started_at: Optional[str] = None
    stable_since = 0.0
    last: Optional[_NameRead] = None

    while True:
        inspection = await radio.inspect()
        if inspection is not None:
            verdict = _name_stopped_or_looping(inspection)
            if verdict is not None:
                return verdict
            running_name: Optional[str] = None
            stored: Optional[str] = None
            if inspection.status == "running":
                running = await read_running()
                running_name = running.network_name if running is not None else None
                if running_name is not None and running_name != name:
                    return NameCheck("wrong_name", running_name=running_name, restart_count=inspection.restart_count)
                stored = await read_stored()
            last = _NameRead(inspection, running_name == name, stored == name)
            if last.on_dbus and last.stored:
                if inspection.started_at != stable_started_at:
                    stable_started_at = inspection.started_at
                    stable_since = monotonic()
                if monotonic() - stable_since >= stable_for_s:
                    return NameCheck("ready", running_name=name, restart_count=inspection.restart_count)
            else:
                stable_started_at = None
        else:
            last = None
        if monotonic() - started >= timeout_s:
            return _name_timed_out(last, name)
        await sleep(interval_s)


@dataclass(frozen=True)
class _NameRead:
    """One read of the container, and where the expected name showed."""

    inspection: RadioInspection
    on_dbus: bool
    stored: bool


def _name_stopped_or_looping(inspection: RadioInspection) -> Optional[NameCheck]:
    if inspection.status in {"exited", "dead"}:
        return NameCheck("exited", exit_code=inspection.exit_code, restart_count=inspection.restart_count)
    if inspection.restarting or inspection.restart_count > 0:
        return NameCheck("crash_loop", exit_code=inspection.exit_code, restart_count=inspection.restart_count)
    return None


def _name_timed_out(last: Optional[_NameRead], name: str) -> NameCheck:
    if last is None:
        return NameCheck("unreadable")
    count = last.inspection.restart_count
    if last.inspection.status != "running":
        return NameCheck("not_running", restart_count=count)
    if last.on_dbus and last.stored:
        # Up on the name without a restart for the whole limit, the last
        # stretch too short to make the window: the limit is the bound.
        return NameCheck("ready", running_name=name, restart_count=count)
    if last.on_dbus or last.stored:
        return NameCheck("unconfirmed", running_name=name if last.on_dbus else None, restart_count=count)
    return NameCheck("no_dbus", restart_count=count)
