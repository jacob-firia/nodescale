# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A network rename's state, record and view, as pure rules."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.core.gateway.rules.network_rename_job import (
    RenameNode,
    RenameRecordError,
    build_rename_view,
    cancelled_result,
    job_from_record,
    job_to_record,
    new_rename_job,
    rename_estimate,
)
from src.core.shared.bulk_jobs.state import TaskStatus

pytestmark = pytest.mark.unit

NOW = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
NOW_EPOCH = NOW.timestamp()


def _node(mac: str, *, online: bool = True, name: str | None = None, kind: str | None = "env_sensor") -> RenameNode:
    return RenameNode(mac=mac, online=online, name=name, device_type=kind, last_heard=NOW_EPOCH - 7200)


def _job(*nodes: RenameNode):
    return new_rename_job("job-1", old_name="Lab-Net-3", new_name="Lab-Net-4", nodes=list(nodes), actor="admin")


def _view(job):
    return build_rename_view(job, now=NOW, now_epoch=NOW_EPOCH)


def test_offline_nodes_are_listed_as_not_sent_from_the_start() -> None:
    job = _job(_node("aa"), _node("bb", online=False, name="R04-T11"))
    view = _view(job)
    assert view.state == "pushing"
    assert view.counts.devices == 2
    assert view.counts.to_send == 1
    assert view.counts.missed == 1
    [missed] = view.missed_devices
    assert (missed.label, missed.type_label, missed.result, missed.reason) == (
        "R04-T11",
        "Environmental sensor",
        "offline",
        "Offline · last heard 2 h ago",
    )
    assert missed.sent is False


def test_with_no_node_online_it_is_ready_to_switch_at_once() -> None:
    assert _job(_node("aa", online=False)).state == "ready_to_switch"
    assert _job().state == "ready_to_switch"


def test_counts_and_reasons_as_the_page_shows_them() -> None:
    job = _job(_node("aa"), _node("bb", kind=None), _node("cc"), _node("dd"), _node("ee"))
    job.task("aa").status = TaskStatus.COMPLETED
    job.task("aa").sent = True
    job.task("bb").mark_failed("")
    job.task("bb").reason = "no_reply"
    job.task("bb").sent = True
    job.task("cc").mark_failed("")
    job.task("cc").reason = "unexpected_reply"
    job.task("cc").sent = True
    job.task("dd").mark_failed("")
    job.task("dd").reason = "went_offline"
    view = _view(job)
    assert view.counts.model_dump(by_alias=False) == {
        "devices": 5,
        "confirmed": 1,
        "missed": 3,
        "to_send": 1,
        "sent": 3,
        "sent_unconfirmed": 2,
    }
    assert view.progress == 80
    reasons = {d.id: (d.type_label, d.reason) for d in view.missed_devices}
    assert reasons == {
        "bb": (None, "No reply after 2 tries"),
        "cc": ("Environmental sensor", "Unexpected reply"),
        "dd": ("Environmental sensor", "Went offline"),
    }
    assert view.note == "Renaming to Lab-Net-4: sending the new name to devices."


def test_time_left_while_sending() -> None:
    job = _job(*[_node(f"n{i}") for i in range(150)])
    assert _view(job).time_left == "About 3 minutes left."
    job.state = "ready_to_switch"
    assert _view(job).time_left is None


@pytest.mark.parametrize(
    ("online", "text"),
    [(0, None), (10, "about 1 to 2 minutes"), (150, "about 2 to 4 minutes"), (1000, "about 12 to 21 minutes")],
)
def test_estimate(online: int, text: str | None) -> None:
    assert rename_estimate(online) == text


def _sent(job, *macs: str) -> None:
    for mac in macs:
        job.task(mac).sent = True


def test_cancel_result_names_the_devices_it_could_not_reach() -> None:
    job = _job(_node("aa", name="R01-T01"), _node("bb", name="R18-T06"), _node("cc", name="R12-T07"))
    _sent(job, "aa", "bb", "cc")
    job.back_name = "Lab-Net-3"
    job.task("aa").back = "reached"
    job.task("bb").back = "no_reply"
    job.task("cc").back = "went_offline"
    tone, headline, detail = cancelled_result(job)
    assert (tone, headline) == ("warning", "Rename cancelled")
    assert detail == (
        "1 of 3 devices is back on Lab-Net-3. R12-T07 and R18-T06 did not answer; if they took the new name, "
        "they go offline the next time they reconnect."
    )


def test_cancel_result_when_every_device_is_back() -> None:
    job = _job(_node("aa"), _node("bb"))
    _sent(job, "aa", "bb")
    job.back_name = "Lab-Net-3"
    job.task("aa").back = job.task("bb").back = "reached"
    assert cancelled_result(job) == (
        "success",
        "Rename cancelled",
        "All 2 devices that were sent the new name are back on Lab-Net-3.",
    )


def test_cancel_result_lists_a_few_names_then_a_count() -> None:
    job = _job(*[_node(f"n{i}", name=f"R0{i}") for i in range(8)])
    _sent(job, *[f"n{i}" for i in range(8)])
    job.back_name = "Lab-Net-3"
    _, _, detail = cancelled_result(job)
    assert detail.startswith("0 of 8 devices are back on Lab-Net-3. R00, R01, R02, R03, R04 and 3 more did not answer")


def test_cancel_result_when_nothing_was_sent() -> None:
    assert cancelled_result(_job(_node("aa", online=False)))[2] == (
        "No device had been sent Lab-Net-4. Every device still uses Lab-Net-3."
    )


def test_the_record_round_trips() -> None:
    job = _job(_node("aa", name="R01-T01"), _node("bb", online=False))
    job.task("aa").mark_completed()
    job.task("aa").sent = True
    job.task("aa").back = "reached"
    job.state = "cancelled"
    job.back_name = "Lab-Net-3"
    job.finished_at = NOW + timedelta(minutes=3)
    job.tone, job.headline, job.detail = cancelled_result(job)

    loaded = job_from_record(job_to_record(job))
    assert job_to_record(loaded) == job_to_record(job)
    assert loaded.task("aa").status == TaskStatus.COMPLETED
    assert loaded.task("bb").reason == "offline"
    assert loaded.resumed is False


@pytest.mark.parametrize(
    "broken",
    [{}, {"version": 2}, {"version": 1, "jobId": "x"}],
)
def test_a_record_it_cannot_read_is_refused(broken: dict[str, object]) -> None:
    with pytest.raises(RenameRecordError):
        job_from_record(broken)


def test_a_record_with_an_unknown_state_is_refused() -> None:
    record = job_to_record(_job(_node("aa")))
    record["state"] = "renaming"
    with pytest.raises(RenameRecordError):
        job_from_record(record)
