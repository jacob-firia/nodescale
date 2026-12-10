# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Post-ingest handler: the safe-hold alarm (TheoryOfOps.md, the safe hold).

The node core runs its application's safe hold in the application's place when
no application can run (none installed, its image taken or damaged, a failed
trial with no copy) or when the application crash-loops: five failures in a
row. It reports ``app.sta`` HOLD with the reason in ``app.err``; in a crash
loop ``app.cur`` still names the application and ``app.holdTry`` counts the
runs the hold has given it, one an hour (shared/features_core.py).

Unlike the failure alarm this is a condition: ACTIVE while the node reports
HOLD, RTN when it leaves it. Each hourly retry briefly ran the application
outside the hold, so one that failed (``holdTry`` rose) is sent as RTN and a
new ACTIVE with the new count: an occurrence, so the operator sees the
retries go by. Framework code: what a product's hold does to its device
comes from the product's pack
(``PackRegistration.app_hold_effects``, by application name), never from here.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.core.alarms.use_cases.alarm_domain import APP_HOLD_ALARM_ID, AlarmEvent
from src.core.firmware.constants import AppError, AppState

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort

log = logging.getLogger(__name__)

# Why no application runs, for a hold that is not a crash loop (app.err).
_WHY: dict[int, str] = {
    AppError.NONE: "no application is installed",
    AppError.INCOMPATIBLE: "the installed application does not run on this core",
    AppError.FS_FORMATTED: "the file system was formatted, and the application is fetched again",
    AppError.DAMAGED: "the installed application is damaged, and is fetched again",
    AppError.SLOT_TAKEN: "a core update took the application's space; it is fetched again after",
    AppError.TRIAL_CRASH: "the new application failed its trial with no previous one to return to",
    AppError.TRIAL_EXIT: "the new application failed its trial with no previous one to return to",
    AppError.TRIAL_TIMEOUT: "the new application failed its trial with no previous one to return to",
    AppError.TRIAL_RESET: "the new application failed its trial with no previous one to return to",
}


def format_app_hold_message(cur: str, err: int, hold_try: int, effect: str) -> str:
    """The alarm's text: the hold, why, the retries for a crash loop, and what
    the product's hold does, when its pack says."""
    if err == AppError.CRASH_LOOP:
        retries = (
            "no hourly retry yet"
            if hold_try == 0
            else ("1 hourly retry so far" if hold_try == 1 else f"{hold_try} hourly retries so far")
        )
        message = f"Safe hold running in place of {cur or 'the application'}: it failed 5 times in a row; {retries}"
    else:
        message = f"Safe hold running: {_WHY.get(err, f'no application can run (app.err {err})')}"
    return f"{message}. {effect}" if effect else message


def make_app_hold_alarm_handler(
    alarm_registry: AlarmRegistry,
    node_registry: NodeRegistry,
    hold_effects: Mapping[str, str] | None = None,
) -> Callable[[StorePort, PollResult], None]:
    """Return a handler that holds an alarm active while a node runs its safe hold.

    ``hold_effects``: application name (``app.cur`` before the ``@``) to a
    sentence on what that application's hold does, from the product's packs.
    """
    effects = dict(hold_effects or {})
    # Per device: the (err, holdTry) of the hold last alarmed, or None out of it.
    last: dict[str, tuple[int, int] | None] = {}

    def handler(_store: StorePort, result: PollResult) -> None:
        if not result.raw_data or "app" not in result.raw_data:
            return
        node = node_registry.get(result.device_id)
        app = node.get_feature_data("app") if node is not None else None
        if not app or not isinstance(app.get("sta"), int):
            return
        held = app["sta"] == AppState.HOLD
        raw_err, raw_try = app.get("err"), app.get("holdTry")
        err: int = raw_err if isinstance(raw_err, int) else 0
        hold_try: int = raw_try if isinstance(raw_try, int) else 0
        now = (err, hold_try) if held else None
        before = last.get(result.device_id)
        last[result.device_id] = now
        if now == before:
            return
        node_id = node_registry.node_for_mac(result.device_id)
        if node_id is None:
            return
        raw_cur = app.get("cur")
        cur: str = raw_cur if isinstance(raw_cur, str) else ""
        if held:
            message = format_app_hold_message(cur, err, hold_try, effects.get(cur.split("@")[0], ""))
        else:
            message = "Safe hold ended: the application runs again"

        def event(*, active: bool) -> AlarmEvent:
            return AlarmEvent(
                node_id=node_id,
                device_id=result.device_id,
                alarm_id=APP_HOLD_ALARM_ID,
                is_active=active,
                causality="binary",
                event_type="alarm_active" if active else "alarm_rtn",
                feature_set="app",
                message=message,
            )

        # A retry within the same hold: the hold paused for it and resumed.
        events = [event(active=False), event(active=True)] if held and before is not None else [event(active=held)]
        alarm_registry.get_or_create(node_id).process_alarm_events(events)
        log.warning("Node %s: %s", node_id, message)

    return handler
