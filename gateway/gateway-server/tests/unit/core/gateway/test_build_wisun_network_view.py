# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the Wi-SUN network card's verdict rule.

The rule compares four facts read fresh on every request -- the saved config,
the name wsbrd stored, the running values and the container state -- and
nothing is remembered, so a notice disappears as soon as the facts agree. The
verdicts are tried in a fixed order and the first match wins; each test below
pins one rung of that order.

Pure: every case is hand-built text and values, no files, no D-Bus, no Docker.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import pytest

from src.core.gateway.ports import RadioInspection, WsbrdConfigRead
from src.core.gateway.rules.build_wisun_network_view import (
    ALL_WISUN_ACTIONS,
    build_wisun_network_view,
    classify_radio,
)

pytestmark = pytest.mark.unit

CONF = "network_name = Lab-Net-3\nsize = MEDIUM\n"
BR_INFO = "pan_id = 0x1a2b\nnetwork_name = Lab\\x2dNet\\x2d3\n"


@dataclass(frozen=True)
class _Running:
    network_name: Optional[str]
    size: Optional[str]


def _inspection(status: str, restart_count: int = 0) -> RadioInspection:
    return RadioInspection(
        status=status,
        restarting=status == "restarting",
        restart_count=restart_count,
        started_at="2026-10-07T09:00:00Z",
        exit_code=0,
    )


_UNSET: Any = object()


def _view(
    *,
    conf: Optional[str] = CONF,
    read_status: str = "ok",
    br_info: Optional[str] = BR_INFO,
    running: Any = _UNSET,
    status: Optional[str] = "running",
    can_edit: bool = True,
    offered: frozenset[str] = ALL_WISUN_ACTIONS,
) -> Any:
    """A healthy gateway on Lab-Net-3 / MEDIUM, with per-test overrides."""
    if running is _UNSET:
        running = _Running("Lab-Net-3", "MEDIUM") if status == "running" else None
    config_read = WsbrdConfigRead(status=read_status, text=conf if read_status == "ok" else None)  # type: ignore[arg-type]
    return build_wisun_network_view(
        config_read=config_read,
        br_info_text=br_info,
        running=running,
        inspection=_inspection(status) if status is not None else None,
        can_edit=can_edit,
        offered_actions=offered,  # type: ignore[arg-type]
    )


def _action_ids(view: Any) -> list[str]:
    return [action.id for action in view.notice.actions]


class TestClassifyRadio:
    def test_running_with_dbus_is_running(self) -> None:
        assert classify_radio(_inspection("running"), dbus_answered=True) == "running"

    def test_running_without_dbus_is_starting(self) -> None:
        assert classify_radio(_inspection("running"), dbus_answered=False) == "starting"

    def test_restarting_is_restarting(self) -> None:
        assert classify_radio(_inspection("restarting", restart_count=4), dbus_answered=False) == "restarting"

    @pytest.mark.parametrize("status", ["exited", "created", "dead"])
    def test_stopped_states(self, status: str) -> None:
        assert classify_radio(_inspection(status), dbus_answered=False) == "stopped"

    def test_unreadable_container_is_unknown(self) -> None:
        assert classify_radio(None, dbus_answered=False) == "unknown"

    def test_dbus_answering_proves_it_runs_even_when_docker_cannot_be_read(self) -> None:
        assert classify_radio(None, dbus_answered=True) == "running"

    def test_a_status_with_no_meaning_here_is_unknown(self) -> None:
        assert classify_radio(_inspection("paused"), dbus_answered=False) == "unknown"


class TestNormal:
    def test_everything_agrees_so_there_is_no_notice(self) -> None:
        view = _view()
        assert view.available is True
        assert view.unavailable_reason is None
        assert view.radio == "running"
        assert view.notice.verdict == "none"
        assert view.notice.tone == "none"
        assert view.notice.headline is None
        assert view.notice.actions == []
        assert view.config_problem is None

    def test_reports_all_three_names_and_both_sizes(self) -> None:
        view = _view()
        assert (view.name.configured, view.name.running, view.name.stored) == ("Lab-Net-3", "Lab-Net-3", "Lab-Net-3")
        assert (view.size.configured, view.size.running) == ("MEDIUM", "MEDIUM")
        assert view.size.label == "Medium · 100 to 1,000 devices"
        assert view.name.note is None
        assert view.size.note is None

    def test_can_edit_is_the_callers_admin_flag(self) -> None:
        assert _view(can_edit=True).can_edit is True
        assert _view(can_edit=False).can_edit is False

    def test_the_builder_leaves_the_operation_to_the_query(self) -> None:
        assert _view().operation is None

    def test_offers_the_three_sizes_with_their_ranges(self) -> None:
        view = _view()
        assert view.size.word == "Medium"
        assert [(o.value, o.word, o.label, o.devices) for o in view.size.options] == [
            ("SMALL", "Small", "Small · under 100 devices", "under 100 devices"),
            ("MEDIUM", "Medium", "Medium · 100 to 1,000 devices", "100 to 1,000 devices"),
            ("LARGE", "Large", "Large · over 1,000 devices", "over 1,000 devices"),
        ]

    def test_gives_the_running_size_as_a_word(self) -> None:
        # The restart dialog says which size the devices still use.
        view = _view(running=_Running("Lab-Net-3", "LARGE"))
        assert (view.size.word, view.size.running_word) == ("Medium", "Large")

    def test_has_no_running_word_while_the_radio_is_stopped(self) -> None:
        assert _view(status="exited").size.running_word is None


class TestSettingsUnavailable:
    @pytest.mark.parametrize("reason", ["not_mounted", "missing", "unreadable"])
    def test_an_unreadable_config_is_not_available(self, reason: str) -> None:
        view = _view(read_status=reason, conf=None)
        assert view.available is False
        assert view.unavailable_reason == f"config_{reason}"
        assert view.notice.verdict == "settings_unavailable"
        assert view.notice.tone == "error"
        assert view.notice.headline == "The network settings cannot be read"
        assert "setup script" in (view.notice.detail or "")
        assert view.name.configured is None
        assert view.size.configured is None

    def test_running_values_still_show_without_the_config(self) -> None:
        view = _view(read_status="not_mounted", conf=None)
        assert view.name.running == "Lab-Net-3"
        assert view.radio == "running"


class TestConfigInvalid:
    def test_a_name_with_spaces(self) -> None:
        """The mock's "Saved name not valid" state, word for word."""
        view = _view(conf="network_name = Lab Net 5\nsize = MEDIUM\n", status="exited")
        assert view.notice.verdict == "config_invalid"
        assert view.notice.tone == "error"
        assert view.notice.headline == "The saved settings are not valid"
        assert view.notice.detail == (
            'The settings file names the network "Lab Net 5". Spaces are not allowed, so the mesh radio '
            "cannot start. Put Lab-Net-3 back, or rename the network."
        )
        assert _action_ids(view) == ["restore_stored_name_and_start", "rename_network"]
        assert [a.label for a in view.notice.actions] == ["Put Lab-Net-3 back and start…", "Rename network…"]
        assert view.name.configured == "Lab Net 5"
        assert view.name.note == "The mesh radio cannot read this name. Its saved network data belongs to Lab-Net-3."
        assert view.config_problem == (
            'The settings file names the network "Lab Net 5". Spaces are not allowed, so the mesh radio cannot start.'
        )

    def test_outranks_a_running_name_difference(self) -> None:
        view = _view(conf="network_name = Lab-Net-3\nsize = HUGE\n", running=_Running("Lab-Net-1", "MEDIUM"))
        assert view.notice.verdict == "config_invalid"

    def test_a_running_radio_is_told_it_will_not_start_again(self) -> None:
        view = _view(conf="network_name = Lab-Net-3\nsize = HUGE\n")
        assert view.config_problem == (
            'The saved size "HUGE" is not one the mesh radio accepts, so it would not start again after a restart.'
        )
        assert view.size.configured is None
        assert view.size.note == 'The mesh radio does not accept the size "HUGE".'

    def test_a_bad_size_offers_no_name_action(self) -> None:
        view = _view(conf="network_name = Lab-Net-3\nsize = HUGE\n", status="exited")
        assert view.notice.detail == (
            'The saved size "HUGE" is not one the mesh radio accepts, so it cannot start. '
            "Set the size to Small, Medium or Large."
        )
        assert _action_ids(view) == []

    def test_without_a_stored_name_only_rename_is_offered(self) -> None:
        view = _view(conf="size = MEDIUM\n", br_info=None, status="exited")
        assert view.config_problem == "The settings file has no network name, so the mesh radio cannot start."
        assert view.notice.detail is not None
        assert view.notice.detail.endswith("Rename the network, or correct the settings file.")
        assert _action_ids(view) == ["rename_network"]

    @pytest.mark.parametrize(
        ("line", "problem"),
        [
            (r"network_name = WP\q", 'The saved name "WP\\q" has a backslash that is not a valid \\xNN code'),
            ("network_name = " + "N" * 33, f'The saved name "{"N" * 33}" is longer than 32 characters'),
        ],
    )
    def test_each_name_problem_is_named(self, line: str, problem: str) -> None:
        view = _view(conf=line + "\n", status="exited")
        assert view.notice.verdict == "config_invalid"
        assert (view.config_problem or "").startswith(problem)


class TestUnconfigured:
    def test_a_fresh_gateway_has_no_name_yet(self) -> None:
        """The mock's "New gateway, no name yet" state."""
        view = _view(
            conf="network_name = UNCONFIGURED\nsize = MEDIUM\n",
            br_info="network_name = UNCONFIGURED\n",
            running=_Running("UNCONFIGURED", "MEDIUM"),
        )
        assert view.notice.verdict == "name_unconfigured"
        assert view.notice.tone == "info"
        assert view.notice.headline == "This gateway has no network name yet"
        assert view.notice.detail == (
            "Devices cannot join until the gateway has a name. Use Rename network, or run the gateway setup script."
        )
        assert _action_ids(view) == ["rename_network"]
        assert view.name.note == "The placeholder from a fresh install."
        assert view.config_problem is None

    def test_outranks_a_stopped_radio(self) -> None:
        view = _view(conf="network_name = UNCONFIGURED\n", br_info=None, status="exited")
        assert view.notice.verdict == "name_unconfigured"


class TestRadioRunning:
    def test_name_changed_outside(self) -> None:
        """The mock's "Name edited by hand" state."""
        view = _view(conf="network_name = Lab-Net-5\nsize = MEDIUM\n")
        assert view.notice.verdict == "name_changed_outside"
        assert view.notice.tone == "warning"
        assert view.notice.headline == "The network name was changed outside this page"
        assert view.notice.detail == (
            "A plain restart will fail: the gateway still holds data for Lab-Net-3 and refuses to start under a new "
            "name. Use Rename network to switch safely, or put Lab-Net-3 back in the file."
        )
        assert _action_ids(view) == ["rename_network"]
        assert view.name.note == "Saved as Lab-Net-5. The mesh is still using Lab-Net-3."

    def test_a_name_change_outranks_a_size_change(self) -> None:
        view = _view(conf="network_name = Lab-Net-5\nsize = LARGE\n")
        assert view.notice.verdict == "name_changed_outside"
        assert view.size.note == "Saved as Large. The mesh is still using Medium."

    def test_restart_needed_for_size(self) -> None:
        """The mock's "Restart needed (size)" state."""
        view = _view(conf="network_name = Lab-Net-3\nsize = L\n")
        assert view.notice.verdict == "restart_needed_size"
        assert view.notice.tone == "warning"
        assert view.notice.headline == "Saved settings are not in use yet"
        assert view.notice.detail == (
            "The size was changed outside this page. The mesh keeps using Medium until the mesh radio restarts. "
            "Devices go offline for a few seconds to about 20 minutes while it restarts."
        )
        assert _action_ids(view) == ["restart_radio"]
        assert view.size.configured == "LARGE"
        assert view.size.running == "MEDIUM"
        assert view.size.label == "Large · over 1,000 devices"
        assert view.size.note == "Saved as Large. The mesh is still using Medium."

    def test_a_running_value_this_wsbrd_does_not_expose_is_not_compared(self) -> None:
        view = _view(conf="network_name = Lab-Net-3\nsize = LARGE\n", running=_Running("Lab-Net-3", None))
        assert view.notice.verdict == "none"
        assert view.size.running is None

    def test_hand_edit_then_correct_restart_shows_nothing(self) -> None:
        """Saved, stored and running all say Lab-Net-5: the facts agree, so no notice."""
        view = _view(
            conf="network_name = Lab-Net-5\nsize = MEDIUM\n",
            br_info="network_name = Lab\\x2dNet\\x2d5\n",
            running=_Running("Lab-Net-5", "MEDIUM"),
        )
        assert view.notice.verdict == "none"


class TestRadioNotRunning:
    @pytest.mark.parametrize("status", ["exited", "restarting"])
    def test_cannot_start_name_mismatch(self, status: str) -> None:
        """The mock's "Radio cannot start: name" state, and the restart loop it causes."""
        view = _view(conf="network_name = Lab-Net-5\nsize = MEDIUM\n", status=status)
        assert view.notice.verdict == "cannot_start_name_mismatch"
        assert view.notice.tone == "error"
        assert view.notice.headline == "The mesh radio cannot start"
        assert view.notice.detail == (
            "The network name was changed to Lab-Net-5 outside this page, but the gateway still holds saved network "
            "data for Lab-Net-3. Choose one:"
        )
        assert _action_ids(view) == ["use_saved_name_and_start", "restore_stored_name_and_start"]
        assert [a.label for a in view.notice.actions] == ["Use Lab-Net-5 and start…", "Put Lab-Net-3 back and start…"]
        assert view.name.note == "Saved as Lab-Net-5. The gateway's saved network data belongs to Lab-Net-3."

    def test_a_mismatch_also_shows_while_docker_briefly_runs_it(self) -> None:
        """In a restart loop the container is "running" for a moment, with no D-Bus."""
        view = _view(conf="network_name = Lab-Net-5\n", status="running", running=None)
        assert view.radio == "starting"
        assert view.notice.verdict == "cannot_start_name_mismatch"

    def test_a_saved_name_outside_the_name_rule_is_not_offered(self) -> None:
        """wsbrd decodes Lab\\x2bNet to Lab+Net and accepts it, but the name rule refuses '+'."""
        view = _view(conf="network_name = Lab\\x2bNet\n", status="exited")
        assert view.notice.verdict == "cannot_start_name_mismatch"
        assert _action_ids(view) == ["restore_stored_name_and_start"]
        assert view.notice.detail is not None
        assert not view.notice.detail.endswith("Choose one:")

    def test_radio_restarting(self) -> None:
        """The mock's "Radio keeps restarting" state: names match, so no button."""
        view = _view(status="restarting")
        assert view.radio == "restarting"
        assert view.notice.verdict == "radio_restarting"
        assert view.notice.tone == "error"
        assert view.notice.headline == "The mesh radio keeps restarting"
        assert view.notice.detail == (
            "It stops within seconds each time. The saved name and size match its saved network data, so this is "
            "not a setting this page can fix. Check the radio hardware, or contact support."
        )
        assert _action_ids(view) == []

    def test_radio_starting(self) -> None:
        view = _view(status="running", running=None)
        assert view.notice.verdict == "radio_starting"
        assert view.notice.tone == "info"
        assert view.notice.headline == "The mesh radio is starting"
        assert _action_ids(view) == []

    def test_radio_stopped(self) -> None:
        """The mock's "Radio stopped" state."""
        view = _view(status="exited")
        assert view.notice.verdict == "radio_stopped"
        assert view.notice.tone == "warning"
        assert view.notice.headline == "The mesh radio is stopped"
        assert view.notice.detail == (
            "No device can reach the gateway until it starts. You can still change the size and name below."
        )
        assert _action_ids(view) == ["start_radio"]
        assert view.size.note == "A new size is used when the radio starts."
        assert view.name.running is None

    def test_no_stored_name_is_never_a_mismatch(self) -> None:
        """wsbrd accepts any name when its storage holds none."""
        view = _view(conf="network_name = Lab-Net-5\n", br_info=None, status="exited")
        assert view.notice.verdict == "radio_stopped"
        assert view.name.stored is None

    def test_an_empty_br_info_is_never_a_mismatch(self) -> None:
        """wsbrd rewrites br-info in place, so a read can catch it empty."""
        view = _view(conf="network_name = Lab-Net-5\n", br_info="", status="exited")
        assert view.notice.verdict == "radio_stopped"


class TestRadioUnknown:
    def test_radio_state_unknown(self) -> None:
        view = _view(status=None, running=None)
        assert view.radio == "unknown"
        assert view.notice.verdict == "radio_state_unknown"
        assert view.notice.tone == "warning"
        assert view.notice.headline == "The mesh radio's state cannot be read"
        assert _action_ids(view) == []


class TestOfferedActions:
    def test_only_offered_actions_are_listed(self) -> None:
        view = _view(
            conf="network_name = Lab-Net-5\n", status="exited", offered=frozenset({"restore_stored_name_and_start"})
        )
        assert _action_ids(view) == ["restore_stored_name_and_start"]

    def test_with_no_routes_there_are_no_buttons_and_no_choice_to_make(self) -> None:
        view = _view(conf="network_name = Lab-Net-5\n", status="exited", offered=frozenset())
        assert view.notice.verdict == "cannot_start_name_mismatch"
        assert _action_ids(view) == []
        assert view.notice.detail == (
            "The network name was changed to Lab-Net-5 outside this page, but the gateway still holds saved network "
            "data for Lab-Net-3."
        )

    def test_the_verdict_does_not_depend_on_what_is_offered(self) -> None:
        for offered in (frozenset(), ALL_WISUN_ACTIONS):
            assert _view(status="exited", offered=offered).notice.verdict == "radio_stopped"


class TestSizeLabels:
    @pytest.mark.parametrize(
        ("size", "label"),
        [
            ("SMALL", "Small · under 100 devices"),
            ("MEDIUM", "Medium · 100 to 1,000 devices"),
            ("LARGE", "Large · over 1,000 devices"),
        ],
    )
    def test_the_offered_sizes_carry_their_device_ranges(self, size: str, label: str) -> None:
        assert _view(conf=f"network_name = Lab-Net-3\nsize = {size}\n").size.label == label

    def test_a_missing_size_is_shown_as_automatic(self) -> None:
        view = _view(conf="network_name = Lab-Net-3\n", running=_Running("Lab-Net-3", "AUTO"))
        assert view.size.configured == "AUTO"
        assert view.size.label is not None
        assert view.size.label.startswith("Automatic")

    def test_a_size_line_the_radio_ignores_is_explained(self) -> None:
        view = _view(conf="network_name = Lab-Net-3\nsize = Large Net\n", running=_Running("Lab-Net-3", "AUTO"))
        assert view.size.configured == "AUTO"
        assert view.size.note == 'The radio ignores the line "size = Large Net", so it uses Automatic.'
