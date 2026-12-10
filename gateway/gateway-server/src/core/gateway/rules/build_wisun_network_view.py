# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Wi-SUN network card: four live facts in, one verdict and its text out.

Pure rule. The facts, all read fresh on every request:

1. the saved name and size, from wsbrd.conf (what the radio starts with);
2. the name wsbrd's saved network data belongs to, from its br-info file;
3. the running name and size, from wsbrd's D-Bus properties;
4. the wsbrd container's state.

Nothing is remembered. A stored "restart needed" flag would go stale the
moment someone fixed things outside the page; comparing the facts on each read
means a notice disappears as soon as they agree again -- after a hand edit
followed by the right restart, say.

Verdicts are tried in this order and the first match wins:

- ``settings_unavailable`` -- wsbrd.conf cannot be read at all;
- ``config_invalid`` -- the file holds a value wsbrd refuses, so it would not
  start on it, whatever the radio is doing now;
- ``name_unconfigured`` -- the deploy placeholder, a gateway never named;
- radio running: ``name_changed_outside`` (saved name differs from the running
  one), then ``restart_needed_size`` (saved size differs), else ``none``;
- radio not running (starting, restarting or stopped):
  ``cannot_start_name_mismatch`` (saved name differs from the stored one -- wsbrd
  refuses to start on storage saved under another name, so this is also what
  a restart loop with a hand-edited name looks like), then
  ``radio_restarting``, ``radio_starting``, ``radio_stopped``;
- radio unknown: ``radio_state_unknown``.

A name difference never offers a plain restart: wsbrd would refuse to start on
storage saved under the old name, taking the mesh down. A size difference may.

Presentation lives here: the frontend renders the headline, detail, notes and
button labels verbatim, and maps the tone to colour and icon only.

Buttons: each verdict names the actions that would resolve it, and a button is
listed only when its action is in ``offered_actions`` -- the actions whose
routes exist. A new route makes its button appear by being offered, without
any change to this rule.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, cast, get_args

from src.core.gateway.rules.wsbrd_conf import (
    UNCONFIGURED_NETWORK_NAME,
    ConfProblem,
    WsbrdConf,
    is_valid_network_name,
    normalize_size,
    parse_br_info,
    parse_wsbrd_conf,
)
from src.core.gateway.use_cases.schemas.gateway_schemas import (
    WisunActionId,
    WisunNetworkName,
    WisunNetworkSize,
    WisunNetworkView,
    WisunNotice,
    WisunNoticeAction,
    WisunNoticeTone,
    WisunOfferedSize,
    WisunRadioState,
    WisunSize,
    WisunSizeOption,
    WisunUnavailableReason,
    WisunVerdict,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from src.core.gateway.ports import RadioInspection, RunningWisunValues, WsbrdConfigRead

# A button: what it does, and its label.
_Action = tuple[WisunActionId, str]

#: Every action a notice can name. Offer a subset: only those with a route.
ALL_WISUN_ACTIONS: frozenset[WisunActionId] = frozenset(get_args(WisunActionId))

# Docker statuses that mean the radio is not running and will not come back by
# itself. "running" and "restarting" are judged separately; anything else
# (paused, removing, a status Docker adds later) is unknown.
_STOPPED_STATUSES = frozenset({"created", "exited", "dead"})

# (word used in a sentence, label with its device range). The ranges for the
# three offered sizes are wsbrd's own (its example wsbrd.conf).
_SIZE_COPY: dict[str, tuple[str, str]] = {
    "CERT": ("Certification", "Certification · for radio testing only"),
    "SMALL": ("Small", "Small · under 100 devices"),
    "MEDIUM": ("Medium", "Medium · 100 to 1,000 devices"),
    "LARGE": ("Large", "Large · over 1,000 devices"),
    "XLARGE": ("Extra large", "Extra large · for the largest networks"),
    "AUTO": ("Automatic", "Automatic · the radio adjusts to the device count"),
}

_UNAVAILABLE_DETAIL: dict[WisunUnavailableReason, str] = {
    "config_not_mounted": (
        "The gateway server has no access to the radio's settings folder. "
        "Run the gateway setup script again to give it access."
    ),
    "config_missing": "The radio's settings file is missing. Run the gateway setup script again to restore it.",
    "config_unreadable": (
        "The gateway server is not allowed to read the radio's settings file. "
        "Run the gateway setup script again to fix its permissions."
    ),
}

_UNAVAILABLE_REASON: dict[str, WisunUnavailableReason] = {
    "not_mounted": "config_not_mounted",
    "missing": "config_missing",
    "unreadable": "config_unreadable",
}

_NAME_PROBLEMS = frozenset({"name_missing", "name_unreadable", "name_bad_escape", "name_too_long"})


def classify_radio(inspection: Optional[RadioInspection], *, dbus_answered: bool) -> WisunRadioState:
    """The mesh radio's state from the container's status and wsbrd's D-Bus.

    wsbrd registers on D-Bus only once its config and storage checks pass, so a
    container Docker calls running is only ``starting`` until D-Bus answers --
    and, in a restart loop, that is all it ever gets to. D-Bus answering proves
    wsbrd runs even when the container cannot be inspected.
    """
    if inspection is None:
        return "running" if dbus_answered else "unknown"
    if inspection.status == "running":
        return "running" if dbus_answered else "starting"
    if inspection.status == "restarting":
        return "restarting"
    if inspection.status in _STOPPED_STATUSES:
        return "stopped"
    return "unknown"


#: The sizes the card offers. CERT is for radio certification, and XLARGE and
#: AUTO are not among the sizes wsbrd's example config recommends for a site;
#: a file that holds one keeps it until someone picks one of these.
OFFERED_SIZES: tuple[WisunOfferedSize, ...] = ("SMALL", "MEDIUM", "LARGE")


def size_word(size: str) -> str:
    """The size as a word in a sentence: ``LARGE`` is "Large"."""
    return _SIZE_COPY[size][0]


def size_label(size: str) -> str:
    """The size with its device range: "Large · over 1,000 devices"."""
    return _SIZE_COPY[size][1]


def _problem_text(problem: ConfProblem, consequence: str) -> str:
    """One sentence saying what is wrong in the file and what it does."""
    text = problem.text or ""
    if problem.kind == "name_missing":
        return f"The settings file has no network name, so {consequence}."
    if problem.kind == "name_unreadable":
        if not text:
            return f"The network name in the settings file is empty, so {consequence}."
        if any(ch.isspace() for ch in text):
            return f'The settings file names the network "{text}". Spaces are not allowed, so {consequence}.'
        return f'The settings file names the network "{text}" in a line the radio cannot read, so {consequence}.'
    if problem.kind == "name_bad_escape":
        return f'The saved name "{text}" has a backslash that is not a valid \\xNN code, so {consequence}.'
    if problem.kind == "name_too_long":
        return f'The saved name "{text}" is longer than 32 characters, so {consequence}.'
    # size_invalid: the mesh radio is named earlier in this sentence, so "it".
    verb = consequence.removeprefix("the mesh radio ")
    return f'The saved size "{text}" is not one the mesh radio accepts, so it {verb}.'


def _name_note(
    conf: WsbrdConf, *, radio: WisunRadioState, running_name: Optional[str], stored: Optional[str]
) -> Optional[str]:
    configured = conf.network_name
    if any(p.kind in _NAME_PROBLEMS for p in conf.problems):
        if conf.network_name_text is None:
            return "The settings file has no network name."
        note = "The mesh radio cannot read this name."
        return f"{note} Its saved network data belongs to {stored}." if stored else note
    if configured == UNCONFIGURED_NETWORK_NAME:
        return "The placeholder from a fresh install."
    if radio == "running":
        if running_name is not None and configured != running_name:
            return f"Saved as {configured}. The mesh is still using {running_name}."
        return None
    if stored is not None and configured != stored:
        return f"Saved as {configured}. The gateway's saved network data belongs to {stored}."
    return None


def _size_note(conf: WsbrdConf, *, radio: WisunRadioState, running_size: Optional[str]) -> Optional[str]:
    if conf.size is None:
        return f'The mesh radio does not accept the size "{conf.size_text}".'
    if conf.size_text is None and conf.ignored_size_text is not None:
        return f'The radio ignores the line "size = {conf.ignored_size_text}", so it uses Automatic.'
    if radio == "running" and running_size is not None and conf.size != running_size:
        return f"Saved as {size_word(conf.size)}. The mesh is still using {size_word(running_size)}."
    if radio == "stopped":
        return "A new size is used when the radio starts."
    return None


class _Notice:
    """Builds the notice, keeping only the buttons whose routes exist."""

    def __init__(self, offered: frozenset[WisunActionId]) -> None:
        self._offered = offered

    def make(
        self,
        verdict: WisunVerdict,
        tone: WisunNoticeTone,
        headline: str,
        detail: str,
        actions: Sequence[_Action] = (),
        *,
        choose_one: bool = False,
    ) -> WisunNotice:
        """A notice; with ``choose_one``, the detail ends by asking for a pick when there is one to make."""
        buttons = [WisunNoticeAction(id=aid, label=label) for aid, label in actions if aid in self._offered]
        if choose_one and len(buttons) > 1:
            detail = f"{detail} Choose one:"
        return WisunNotice(verdict=verdict, tone=tone, headline=headline, detail=detail, actions=buttons)


def _config_invalid_notice(notice: _Notice, conf: WsbrdConf, config_problem: str, stored: Optional[str]) -> WisunNotice:
    actions: list[_Action] = []
    if any(p.kind in _NAME_PROBLEMS for p in conf.problems):
        advice = (
            f"Put {stored} back, or rename the network."
            if stored
            else "Rename the network, or correct the settings file."
        )
        if stored:
            actions.append(("restore_stored_name_and_start", f"Put {stored} back and start…"))
        actions.append(("rename_network", "Rename network…"))
    else:
        advice = "Set the size to Small, Medium or Large."
    return notice.make(
        "config_invalid", "error", "The saved settings are not valid", f"{config_problem} {advice}", actions
    )


def _radio_running_notice(
    notice: _Notice, conf: WsbrdConf, running_name: Optional[str], running_size: Optional[str]
) -> WisunNotice:
    if running_name is not None and conf.network_name != running_name:
        return notice.make(
            "name_changed_outside",
            "warning",
            "The network name was changed outside this page",
            f"A plain restart will fail: the gateway still holds data for {running_name} and refuses to start "
            f"under a new name. Use Rename network to switch safely, or put {running_name} back in the file.",
            (("rename_network", "Rename network…"),),
        )
    if running_size is not None and conf.size is not None and conf.size != running_size:
        return notice.make(
            "restart_needed_size",
            "warning",
            "Saved settings are not in use yet",
            f"The size was changed outside this page. The mesh keeps using {size_word(running_size)} until "
            "the mesh radio restarts. Devices go offline for a few seconds to about 20 minutes while it restarts.",
            (("restart_radio", "Restart mesh radio…"),),
        )
    return WisunNotice(verdict="none", tone="none", headline=None, detail=None)


def _radio_down_notice(
    notice: _Notice, saved_name: Optional[str], stored: Optional[str], radio: WisunRadioState
) -> WisunNotice:
    """The radio is starting, restarting or stopped."""
    if stored is not None and saved_name is not None and saved_name != stored:
        actions: list[_Action] = []
        if is_valid_network_name(saved_name):
            actions.append(("use_saved_name_and_start", f"Use {saved_name} and start…"))
        actions.append(("restore_stored_name_and_start", f"Put {stored} back and start…"))
        return notice.make(
            "cannot_start_name_mismatch",
            "error",
            "The mesh radio cannot start",
            f"The network name was changed to {saved_name} outside this page, but the gateway still holds saved "
            f"network data for {stored}.",
            actions,
            choose_one=True,
        )
    if radio == "restarting":
        return notice.make(
            "radio_restarting",
            "error",
            "The mesh radio keeps restarting",
            "It stops within seconds each time. The saved name and size match its saved network data, so this is "
            "not a setting this page can fix. Check the radio hardware, or contact support.",
        )
    if radio == "starting":
        return notice.make(
            "radio_starting",
            "info",
            "The mesh radio is starting",
            "Devices can reach the gateway again within a few seconds. Refresh this page to check.",
        )
    return notice.make(
        "radio_stopped",
        "warning",
        "The mesh radio is stopped",
        "No device can reach the gateway until it starts. You can still change the size and name below.",
        (("start_radio", "Start mesh radio…"),),
    )


def _notice(
    conf: Optional[WsbrdConf],
    *,
    unavailable_reason: Optional[WisunUnavailableReason],
    radio: WisunRadioState,
    running_name: Optional[str],
    running_size: Optional[str],
    stored: Optional[str],
    config_problem: Optional[str],
    offered: frozenset[WisunActionId],
) -> WisunNotice:
    """The one notice that applies: the first match in the order the module docstring gives."""
    notice = _Notice(offered)
    if conf is None or unavailable_reason is not None:
        return notice.make(
            "settings_unavailable",
            "error",
            "The network settings cannot be read",
            _UNAVAILABLE_DETAIL[unavailable_reason or "config_unreadable"],
        )
    if config_problem is not None:
        return _config_invalid_notice(notice, conf, config_problem, stored)
    if conf.network_name == UNCONFIGURED_NETWORK_NAME:
        return notice.make(
            "name_unconfigured",
            "info",
            "This gateway has no network name yet",
            "Devices cannot join until the gateway has a name. Use Rename network, or run the gateway setup script.",
            (("rename_network", "Rename network…"),),
        )
    if radio == "running":
        return _radio_running_notice(notice, conf, running_name, running_size)
    if radio == "unknown":
        return notice.make(
            "radio_state_unknown",
            "warning",
            "The mesh radio's state cannot be read",
            "The gateway cannot tell whether the mesh radio is running. The saved name and size below are read "
            "from its settings file.",
        )
    return _radio_down_notice(notice, conf.network_name, stored, radio)


def build_wisun_network_view(
    *,
    config_read: WsbrdConfigRead,
    br_info_text: Optional[str],
    running: Optional[RunningWisunValues],
    inspection: Optional[RadioInspection],
    can_edit: bool,
    offered_actions: frozenset[WisunActionId],
    can_rename: bool = False,
) -> WisunNetworkView:
    """Compose the Wi-SUN card from the four live facts.

    Args:
        config_read: The outcome of reading wsbrd.conf.
        br_info_text: The text of wsbrd's br-info, or None when unreadable.
        running: wsbrd's D-Bus values, or None when it did not answer.
        inspection: The wsbrd container's state, or None when unreadable.
        can_edit: Whether the caller may change the size and the radio (operator+).
        offered_actions: The actions whose routes exist and the caller's role
            may take; only these become buttons.
        can_rename: Whether the caller may rename the network (operator+).
    """
    radio = classify_radio(inspection, dbus_answered=running is not None)
    running_name = running.network_name if running is not None else None
    running_size = normalize_size(running.size) if running is not None and running.size is not None else None
    stored = parse_br_info(br_info_text)

    conf: Optional[WsbrdConf] = None
    unavailable_reason: Optional[WisunUnavailableReason] = None
    if config_read.status == "ok" and config_read.text is not None:
        conf = parse_wsbrd_conf(config_read.text)
    else:
        unavailable_reason = _UNAVAILABLE_REASON.get(config_read.status, "config_unreadable")

    config_problem: Optional[str] = None
    if conf is not None and conf.problems:
        consequence = (
            "the mesh radio would not start again after a restart"
            if radio == "running"
            else "the mesh radio cannot start"
        )
        config_problem = " ".join(_problem_text(p, consequence) for p in conf.problems)

    notice = _notice(
        conf,
        unavailable_reason=unavailable_reason,
        radio=radio,
        running_name=running_name,
        running_size=running_size,
        stored=stored,
        config_problem=config_problem,
        offered=offered_actions,
    )

    name = WisunNetworkName(configured=None, running=running_name, stored=stored, note=None)
    size = WisunNetworkSize(
        configured=None,
        running=cast("Optional[WisunSize]", running_size),
        label=None,
        note=None,
        word=None,
        running_word=size_word(running_size) if running_size is not None else None,
        options=[
            WisunSizeOption(
                value=value, word=size_word(value), label=size_label(value), devices=size_label(value).split(" · ")[1]
            )
            for value in OFFERED_SIZES
        ],
    )
    if conf is not None:
        # A name the radio cannot read is still shown as written, so the
        # operator can see what is wrong with it.
        name.configured = conf.network_name if conf.network_name is not None else conf.network_name_text
        name.note = _name_note(conf, radio=radio, running_name=running_name, stored=stored)
        # parse_wsbrd_conf yields only wsbrd's own size names (or None).
        size.configured = cast("Optional[WisunSize]", conf.size)
        size.label = size_label(conf.size) if conf.size is not None else None
        size.word = size_word(conf.size) if conf.size is not None else None
        size.note = _size_note(conf, radio=radio, running_size=running_size)

    return WisunNetworkView(
        available=conf is not None,
        unavailable_reason=unavailable_reason,
        name=name,
        size=size,
        config_problem=config_problem,
        radio=radio,
        notice=notice,
        can_edit=can_edit,
        can_rename=can_rename,
        operation=None,
    )
