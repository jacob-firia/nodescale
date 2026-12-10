# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The multicast update: a chain of campaigns, each applied to the nodes that staged it, no fallback."""

from __future__ import annotations

import copy
from types import SimpleNamespace
from typing import Any

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.core.devices.records import NodeConfig
from src.core.firmware.constants import COMMIT_REARM_DELAY_SEC, AppError, AppState, FwOtaError, FwOtaState
from src.core.mfota.entities import (
    Campaign,
    CampaignStatus,
    NodeOutcome,
    NotUpdatedReason,
    PauseReason,
    StepPhase,
    Update,
    UpdatePauseReason,
    UpdateStatus,
)
from src.core.mfota.rules.update_rules import COMMIT_ATTEMPTS, step_order
from src.core.mfota.schemas import MulticastMeshOption
from src.core.mfota.use_cases import update_service as svc_module
from src.core.mfota.use_cases.campaign_service import CampaignConflictError, CampaignError
from src.core.mfota.use_cases.update_service import ApplyPacing, MulticastUpdateService
from src.core.shared.clock import TestClock, now, reset_clock, set_clock
from src.mesh.features_desc import NODE_SET
from src.packs.demo.registration import WP2_FIRST_RECEIVER

pytestmark = pytest.mark.unit


class _Store:
    def __init__(self, configs: list[NodeConfig]) -> None:
        self._configs = configs

    def get_all(self, record_type: Any) -> list[Any]:
        return list(self._configs) if record_type is NodeConfig else []

    def get(self, record_type: Any, key: str) -> Any:
        if record_type is not NodeConfig:
            return None
        return next((c for c in self._configs if c.node_id == key), None)


class _Repo:
    def __init__(self, update: Update | None = None) -> None:
        self.saved: Update | None = update

    def load_latest(self) -> Update | None:
        return copy.deepcopy(self.saved)

    def save(self, update: Update) -> None:
        self.saved = copy.deepcopy(update)


class _Rollouts:
    def __init__(self) -> None:
        self.held: set[str] = set()

    def get_active_node_ids(self) -> set[str]:
        return set(self.held)


class _Spawner:
    def __init__(self) -> None:
        self.coros: list[Any] = []

    def spawn(self, coro: Any, *, name: str) -> Any:
        coro.close()  # the tests drive tick() themselves
        self.coros.append(name)


class _Campaigns:
    """The campaign service as the update sees it: start, watch, stop."""

    def __init__(self) -> None:
        self.current: Campaign | None = None
        self.started: list[dict[str, Any]] = []
        self.reserved: str | None = None
        self.missing_images: set[tuple[str, str]] = set()
        self.signed_images: set[tuple[str, str]] = set()
        self.stops = 0
        self.log: list[str] = []

    def meshes(self) -> list[MulticastMeshOption]:
        return [MulticastMeshOption(id="subghz", technology="wisun", default_rate_pps=1.0, max_rate_pps=4.0)]

    def campaign(self) -> Campaign | None:
        return self.current

    def reserve(self, owner: str) -> None:
        self.reserved = owner

    def release(self, owner: str) -> None:
        if self.reserved == owner:
            self.reserved = None

    def check_image(self, processor: str, version: str, mesh_id: str | None = None) -> None:
        if (processor, version) in self.missing_images:
            raise CampaignError(f"{processor} {version} is not in the firmware library")

    def sends_signed(self, processor: str, version: str) -> bool:
        return (processor, version) in self.signed_images

    def active_campaign_id(self) -> str | None:
        return self.current.campaign_id if self.current is not None and self.current.is_active else None

    def held_node_ids(self) -> set[str]:
        c = self.current
        return set(c.node_ids) if c is not None and c.is_active else set()

    async def read_ahead(self, images: dict[str, str]) -> None:
        self.log.extend(f"read {p} {v}" for p, v in images.items())

    def start_campaign(self, **kw: Any) -> Campaign:
        self.started.append(kw)
        self.log.append(f"start {kw['processor']} {kw['version']}")
        self.current = Campaign(
            campaign_id=kw["campaign_id"], processor=kw["processor"], version=kw["version"], image_id=1,
            image_size=100, frag_size=100, frag_count=1, packets_per_pass=1, rate_pps=1.0, parity=True,
            node_ids=list(kw["node_ids"]), created_by=kw["created_by"], created_at=now(),
        )  # fmt: skip
        return self.current

    def stop(self) -> Campaign:
        assert self.current is not None
        self.current.status = CampaignStatus.STOPPED
        self.stops += 1
        return self.current

    def pause(self) -> Campaign:
        assert self.current is not None
        self.current.status, self.current.pause_reason = CampaignStatus.PAUSED, PauseReason.OPERATOR
        return self.current

    def resume(self) -> Campaign:
        assert self.current is not None
        self.current.status, self.current.pause_reason = CampaignStatus.RUNNING, None
        return self.current

    def pause_by_itself(self, reason: PauseReason) -> None:
        assert self.current is not None
        self.current.status, self.current.pause_reason = CampaignStatus.PAUSED, reason


@pytest.fixture
def clock() -> Any:
    c = TestClock()
    set_clock(c)
    yield c
    reset_clock()


async def test_a_signed_bundle_step_refuses_a_core_that_cannot_read_one(parts: SimpleNamespace) -> None:
    parts.campaigns.signed_images.add(("app", "envsensor@0.3.0"))
    _report(parts.registry, 1, NODE_SET, {"fwMainCur": 1.2})
    _report(parts.registry, 2, NODE_SET, {"fwMainCur": 1.3})
    by_id = {c.node_id: c for c in _service(parts).candidates({"app": "envsensor@0.3.0"}).items}
    assert (by_id["node-1"].eligible, by_id["node-1"].selectable) == (False, False)
    assert by_id["node-1"].reason == "Main 1.2 cannot read a signed bundle (needs 1.3+)"
    assert by_id["node-2"].eligible


N = 3


@pytest.fixture
def fleet(clock: Any) -> tuple[_Store, NodeRegistry]:
    registry = NodeRegistry()
    configs = []
    for i in range(1, N + 1):
        node = registry.get_or_create(f"MAC-{i}")
        node.merge_feature_data(
            NODE_SET,
            {
                "fwMainCur": 1.0,
                "fwMainSet": 0.0,
                "fwCoprocCur": 2.0,
                "fwCoprocSet": 0.0,
                "fwMainSta": 0,
                "fwCoprocSta": 0,
            },
        )
        node.merge_feature_data("app", {"cur": "envsensor@0.2.0", "set": "envsensor@0.2.0", "sta": AppState.ACTIVE})
        node.merge_feature_data("envsns", {})
        _online(registry, i)
        configs.append(NodeConfig(node_id=f"node-{i}", device_id=f"MAC-{i}", name=f"Node {i}"))
    return _Store(configs), registry


def _online(registry: NodeRegistry, i: int, *, online: bool = True) -> None:
    registry.get_or_create(f"MAC-{i}").update_connectivity(
        status="online" if online else "offline", poll_count=1, response_count=1, failed_polls=0, last_seen=None,
        uri=None,
    )  # fmt: skip


def _report(registry: NodeRegistry, i: int, feature: str, words: dict[str, Any]) -> None:
    registry.get_or_create(f"MAC-{i}").merge_feature_data(feature, words)


class _Writes(list[tuple[str, str, Any]]):
    """(node, feature.prop, value) per write."""

    def of(self, prop: str) -> list[tuple[str, Any]]:
        return [(w, v) for w, p, v in self if p == prop]


@pytest.fixture
def writes(monkeypatch: pytest.MonkeyPatch, fleet: tuple[_Store, NodeRegistry]) -> _Writes:
    """Record apply writes and echo the goals (not the one-shot commit) into the twin."""
    _, registry = fleet
    log = _Writes()

    def fake_set(*, node_id: str, properties: dict, **_: Any) -> Any:
        ((feature, written),) = properties.items()
        ((prop, value),) = written.items()
        log.append((node_id, f"{feature}.{prop}", value))
        if prop != "fwMainCmt":
            registry.get_or_create(node_id.replace("node-", "MAC-")).merge_feature_data(feature, {prop: value})
        return SimpleNamespace(status="queued")

    monkeypatch.setattr(svc_module, "set_device_properties", fake_set)
    return log


@pytest.fixture
def parts(fleet: tuple[_Store, NodeRegistry], writes: _Writes) -> SimpleNamespace:
    store, registry = fleet
    return SimpleNamespace(
        repo=_Repo(), campaigns=_Campaigns(), rollouts=_Rollouts(), spawner=_Spawner(), store=store,
        registry=registry, pacing=ApplyPacing(max_concurrent=10, timeout_s=1800.0), writes=writes,
    )  # fmt: skip


def _service(p: SimpleNamespace) -> MulticastUpdateService:
    service = MulticastUpdateService(
        repo=p.repo, campaigns=p.campaigns, rollouts=p.rollouts, spawner=p.spawner, store=p.store,
        node_registry=p.registry, mesh_service=None, receiver_roles={"env_sensor": WP2_FIRST_RECEIVER},
        apply_pacing=lambda: p.pacing,
    )  # fmt: skip
    service.start()
    return service


ALL = [f"node-{i}" for i in range(1, N + 1)]


def _start(service: MulticastUpdateService, targets: dict[str, str], ids: list[str] | None = None) -> Update:
    return service.start_update(update_id="u-1", targets=targets, node_ids=ids or ALL, created_by="op")


def _enroll_and_stage_main(registry: NodeRegistry, i: int, version: float) -> None:
    _report(
        registry,
        i,
        NODE_SET,
        {"fwMainSet": -version, "fwMainSta": FwOtaState.ARMED, "fwMainArm": version, "fwMainPct": 100},
    )


def _run_main_on(registry: NodeRegistry, i: int, version: float) -> None:
    """The node took the commit, rebooted and rejoined: it runs the image, its enrollment met."""
    _report(
        registry, i, NODE_SET, {"fwMainCur": version, "fwMainSet": 0.0, "fwMainSta": FwOtaState.IDLE, "fwMainArm": 0.0}
    )


# ─── the steps ──────────────────────────────────────────────────────────


def test_steps_run_in_the_rollouts_order() -> None:
    assert step_order({"app": "envsensor@0.3.0", "main": "1.2", "coproc": "2.1"}) == [
        ("coproc", "2.1"), ("main", "1.2"), ("app", "envsensor@0.3.0"),
    ]  # fmt: skip
    with pytest.raises(ValueError, match="not dsp"):
        step_order({"dsp": "1.0"})


async def test_start_holds_the_nodes_and_the_sender(parts: SimpleNamespace) -> None:
    service = _service(parts)
    update = _start(service, {"main": "1.2"})
    assert parts.campaigns.reserved == update.update_id
    assert service.held_node_ids() == set(ALL)
    assert parts.repo.saved.status is UpdateStatus.RUNNING
    with pytest.raises(CampaignConflictError):
        _start(service, {"main": "1.2"})


BOTH = {"main": "1.2", "app": "envsensor@0.3.0"}


@pytest.mark.parametrize(
    ("setup", "targets", "error"),
    [
        (lambda p: p.rollouts.held.add("node-2"), BOTH, CampaignConflictError),
        (lambda p: p.campaigns.missing_images.add(("app", "envsensor@0.3.0")), BOTH, CampaignError),
        (lambda p: None, {}, CampaignError),
    ],
    ids=["a node in a rollout", "an image not in the library", "nothing to send"],
)
async def test_start_refuses(
    parts: SimpleNamespace, setup: Any, targets: dict[str, str], error: type[Exception]
) -> None:
    setup(parts)
    service = _service(parts)
    with pytest.raises(error):
        _start(service, targets)
    assert parts.campaigns.reserved is None


async def test_a_step_no_node_needs_is_skipped(parts: SimpleNamespace) -> None:
    service = _service(parts)
    _start(service, {"coproc": "2.0", "main": "1.2"})  # every node already runs coproc 2.0
    await service.tick()
    update = parts.repo.saved
    assert update.steps[0].phase is StepPhase.SKIPPED
    assert update.steps[1].phase is StepPhase.SENDING
    assert [s["processor"] for s in parts.campaigns.started] == ["main"]
    assert parts.campaigns.started[0]["owner"] == "u-1"


async def test_a_step_reads_its_image_ahead_of_starting_its_campaign(parts: SimpleNamespace) -> None:
    service = _service(parts)
    _start(service, {"main": "1.2"})
    await service.tick()
    assert parts.campaigns.log == ["read main 1.2", "start main 1.2"]


async def test_a_node_already_running_a_version_passes_through_its_step(parts: SimpleNamespace) -> None:
    _report(parts.registry, 2, NODE_SET, {"fwMainCur": 1.2})
    service = _service(parts)
    _start(service, {"main": "1.2"})
    await service.tick()
    assert parts.campaigns.started[0]["node_ids"] == ["node-1", "node-3"]


# ─── sending ends ───────────────────────────────────────────────────────


async def test_sending_ends_when_every_node_has_staged(parts: SimpleNamespace) -> None:
    service = _service(parts)
    _start(service, {"main": "1.2"})
    await service.tick()
    for i in (1, 2):
        _enroll_and_stage_main(parts.registry, i, 1.2)
    await service.tick()
    assert parts.campaigns.stops == 0, "node 3 has not staged yet"

    _enroll_and_stage_main(parts.registry, 3, 1.2)
    await service.tick()
    step = parts.repo.saved.steps[0]
    assert parts.campaigns.stops == 1
    assert step.phase is StepPhase.APPLYING
    assert sorted(step.staged_ids) == ALL


async def test_the_idle_guard_ends_sending_and_the_rest_are_not_updated_with_the_reason(
    parts: SimpleNamespace,
) -> None:
    service = _service(parts)
    _start(service, {"main": "1.2"})
    await service.tick()
    _enroll_and_stage_main(parts.registry, 1, 1.2)
    _report(parts.registry, 2, NODE_SET, {"fwMainSet": -1.2, "fwMainSta": FwOtaState.DOWNLOADING, "fwMainPct": 62})
    _report(parts.registry, 3, NODE_SET, {"fwMainSet": -1.2, "fwMainSta": FwOtaState.IDLE, "fwMainPct": 0})
    _online(parts.registry, 3, online=False)
    parts.campaigns.pause_by_itself(PauseReason.IDLE_GUARD)

    await service.tick()
    update = parts.repo.saved
    assert update.steps[0].staged_ids == ["node-1"]
    assert parts.campaigns.current.status is CampaignStatus.STOPPED
    r2, r3 = update.results["node-2"], update.results["node-3"]
    assert (r2.outcome, r2.reason, r2.detail, r2.pct) == (
        NodeOutcome.NOT_UPDATED, NotUpdatedReason.STALLED, "stalled at 62 %", 62,
    )  # fmt: skip
    assert (r3.reason, r3.step) == (NotUpdatedReason.OFFLINE, "main")
    assert service.held_node_ids() == {"node-1"}, "a node out of the update is released"


async def test_a_receiver_error_and_silence_are_named(parts: SimpleNamespace) -> None:
    service = _service(parts)
    _start(service, {"main": "1.2"})
    await service.tick()
    _report(
        parts.registry,
        1,
        NODE_SET,
        {"fwMainSet": -1.2, "fwMainSta": FwOtaState.ERROR, "fwMainErr": FwOtaError.SLOT_BUSY},
    )
    _report(parts.registry, 2, NODE_SET, {"fwMainSet": -1.2, "fwMainSta": FwOtaState.IDLE, "fwMainPct": 0})
    service.apply_now()
    await service.tick()
    results = parts.repo.saved.results
    assert results["node-1"].reason is NotUpdatedReason.RECEIVE_ERROR
    assert "slot busy" in results["node-1"].detail
    assert results["node-2"].reason is NotUpdatedReason.NEVER_RECEIVED
    assert results["node-3"].reason is NotUpdatedReason.NOT_ENROLLED, "node 3 never echoed its enrollment"


async def test_a_campaign_paused_by_its_operator_pauses_the_update(parts: SimpleNamespace) -> None:
    service = _service(parts)
    _start(service, {"main": "1.2"})
    await service.tick()
    parts.campaigns.pause_by_itself(PauseReason.OPERATOR)
    await service.tick()
    assert parts.repo.saved.status is UpdateStatus.PAUSED
    service.resume()
    assert parts.campaigns.current.status is CampaignStatus.RUNNING
    assert parts.repo.saved.status is UpdateStatus.RUNNING


async def test_pause_and_resume_carry_to_the_campaign(parts: SimpleNamespace) -> None:
    service = _service(parts)
    _start(service, {"main": "1.2"})
    await service.tick()
    service.pause()
    assert parts.campaigns.current.status is CampaignStatus.PAUSED
    await service.tick()
    assert parts.repo.saved.steps[0].phase is StepPhase.SENDING, "a paused update does not move"
    service.resume()
    assert parts.campaigns.current.status is CampaignStatus.RUNNING


# ─── apply ──────────────────────────────────────────────────────────────


async def _to_apply(service: MulticastUpdateService, parts: SimpleNamespace, targets: dict[str, str]) -> None:
    _start(service, targets)
    await service.tick()
    for i in range(1, N + 1):
        _enroll_and_stage_main(parts.registry, i, 1.2)
    await service.tick()


async def test_a_main_apply_is_the_commit_alone_paced_by_max_concurrent(parts: SimpleNamespace) -> None:
    parts.pacing = ApplyPacing(max_concurrent=2, timeout_s=1800.0)
    service = _service(parts)
    await _to_apply(service, parts, {"main": "1.2"})
    await service.tick()
    assert [p for _, p, _ in parts.writes] == ["node.fwMainCmt", "node.fwMainCmt"], "no goal: nothing to download"
    assert all(v == 1.2 for _, _, v in parts.writes)

    _run_main_on(parts.registry, 1, 1.2)
    await service.tick()
    assert len(parts.writes) == 3, "a finished node frees a place"
    for i in (2, 3):
        _run_main_on(parts.registry, i, 1.2)
    await service.tick()
    update = parts.repo.saved
    assert update.status is UpdateStatus.DONE
    assert {r.outcome for r in update.results.values()} == {NodeOutcome.UPDATED}
    assert parts.campaigns.reserved is None
    assert service.held_node_ids() == set()


async def test_a_commit_is_sent_again_while_the_node_stays_armed_then_fails(parts: SimpleNamespace, clock: Any) -> None:
    service = _service(parts)
    await _to_apply(service, parts, {"main": "1.2"})
    await service.tick()
    assert len(parts.writes.of("node.fwMainCmt")) == N
    for _ in range(COMMIT_ATTEMPTS - 1):
        clock.advance(COMMIT_REARM_DELAY_SEC)
        await service.tick()
    assert [w for w, _ in parts.writes.of("node.fwMainCmt")].count("node-1") == COMMIT_ATTEMPTS
    clock.advance(COMMIT_REARM_DELAY_SEC)
    await service.tick()
    result = parts.repo.saved.results["node-1"]
    assert (result.reason, result.detail) == (NotUpdatedReason.APPLY_FAILED, "still on the old image after 3 commits")


async def test_an_apply_that_never_reports_times_out(parts: SimpleNamespace, clock: Any) -> None:
    service = _service(parts)
    await _to_apply(service, parts, {"main": "1.2"})
    await service.tick()
    for i in range(1, N + 1):
        _report(parts.registry, i, NODE_SET, {"fwMainSta": FwOtaState.COMMITTING})
    _online(parts.registry, 1, online=False)
    clock.advance(1800)
    await service.tick()
    results = parts.repo.saved.results
    assert results["node-1"].reason is NotUpdatedReason.APPLY_TIMEOUT
    assert results["node-1"].detail == "did not come back on the new image"
    assert parts.repo.saved.status is UpdateStatus.DONE


async def test_a_staged_node_offline_at_apply_waits_then_times_out(parts: SimpleNamespace, clock: Any) -> None:
    service = _service(parts)
    _start(service, {"main": "1.2"})
    await service.tick()
    for i in range(1, N + 1):
        _enroll_and_stage_main(parts.registry, i, 1.2)
    _online(parts.registry, 2, online=False)
    await service.tick()
    assert parts.repo.saved.steps[0].phase is StepPhase.APPLYING
    assert "node-2" not in [w for w, _ in parts.writes.of("node.fwMainCmt")]
    clock.advance(1800)
    await service.tick()
    assert parts.repo.saved.results["node-2"].detail == "offline while waiting to apply"


async def test_the_next_step_takes_only_the_nodes_that_applied(parts: SimpleNamespace) -> None:
    service = _service(parts)
    await _to_apply(service, parts, {"main": "1.2", "app": "envsensor@0.3.0"})
    await service.tick()
    _run_main_on(parts.registry, 1, 1.2)
    _run_main_on(parts.registry, 2, 1.2)
    _report(parts.registry, 3, NODE_SET, {"fwMainSta": FwOtaState.ERROR, "fwMainErr": FwOtaError.VERIFY_FAILED})
    await service.tick()
    update = parts.repo.saved
    assert update.results["node-3"].reason is NotUpdatedReason.APPLY_FAILED
    assert update.steps[1].phase is StepPhase.SENDING
    assert parts.campaigns.started[1]["processor"] == "app"
    assert parts.campaigns.started[1]["node_ids"] == ["node-1", "node-2"]


async def test_a_coproc_apply_writes_the_goal_and_withdraws_it_on_failure(parts: SimpleNamespace) -> None:
    service = _service(parts)
    _start(service, {"coproc": "2.1"})
    await service.tick()
    for i in range(1, N + 1):
        _report(parts.registry, i, NODE_SET, {"fwCoprocSet": -2.1, "fwCoprocSta": FwOtaState.ARMED, "fwCoprocPct": 100})
    await service.tick()
    await service.tick()
    assert [v for _, v in parts.writes.of("node.fwCoprocSet")] == [2.1, 2.1, 2.1]
    _report(parts.registry, 1, NODE_SET, {"fwCoprocCur": 2.1, "fwCoprocSta": FwOtaState.IDLE})
    _report(parts.registry, 2, NODE_SET, {"fwCoprocSta": FwOtaState.ERROR, "fwCoprocErr": FwOtaError.COPROC_RPC_FAILED})
    await service.tick()
    assert ("node-2", 0.0) in parts.writes.of("node.fwCoprocSet"), (
        "a failed coprocessor apply is withdrawn, not downloaded"
    )
    assert parts.repo.saved.results["node-2"].reason is NotUpdatedReason.APPLY_FAILED


async def test_a_bundle_apply_writes_the_goal_and_a_failed_trial_is_named(parts: SimpleNamespace) -> None:
    service = _service(parts)
    _start(service, {"app": "envsensor@0.3.0"})
    await service.tick()
    for i in range(1, N + 1):
        _report(parts.registry, i, "app", {"set": "-envsensor@0.3.0", "sta": AppState.STAGED})
    await service.tick()
    await service.tick()
    assert [v for _, v in parts.writes.of("app.set")] == ["envsensor@0.3.0"] * N
    _report(parts.registry, 1, "app", {"cur": "envsensor@0.3.0", "sta": AppState.ACTIVE})
    _report(parts.registry, 2, "app", {"sta": AppState.FAILED, "err": AppError.TRIAL_CRASH})
    _report(parts.registry, 3, "app", {"cur": "envsensor@0.3.0", "sta": AppState.ACTIVE})
    await service.tick()
    update = parts.repo.saved
    assert update.status is UpdateStatus.DONE
    assert update.results["node-2"].detail == "failed its trial (crash); kept the application it had"
    assert [w for w, r in update.results.items() if r.outcome is NodeOutcome.UPDATED] == ["node-1", "node-3"]


# ─── the end ────────────────────────────────────────────────────────────


async def test_cancel_ends_the_update_and_names_the_unfinished(parts: SimpleNamespace) -> None:
    finished: list[Update] = []
    service = _service(parts)
    service.on_finished(finished.append)
    _start(service, {"main": "1.2"})
    await service.tick()
    service.cancel()
    update = parts.repo.saved
    assert update.status is UpdateStatus.CANCELLED
    assert parts.campaigns.current.status is CampaignStatus.STOPPED
    assert {r.reason for r in update.results.values()} == {NotUpdatedReason.CANCELLED}
    assert parts.campaigns.reserved is None
    assert [u.update_id for u in finished] == ["u-1"]


async def test_a_running_update_comes_back_paused_after_a_restart(parts: SimpleNamespace) -> None:
    service = _service(parts)
    _start(service, {"main": "1.2"})
    parts.campaigns.reserved = None
    restarted = _service(parts)
    assert parts.repo.saved.status is UpdateStatus.PAUSED
    assert parts.repo.saved.pause_reason is UpdatePauseReason.GATEWAY_RESTART
    assert parts.campaigns.reserved == "u-1", "a restored update still holds the sender"
    assert restarted.held_node_ids() == set(ALL)


async def test_the_status_and_devices_read_where_each_node_stands(parts: SimpleNamespace) -> None:
    service = _service(parts)
    await _to_apply(service, parts, {"main": "1.2"})
    await service.tick()
    view = service.status()
    assert view is not None
    assert (view.status, view.steps[0].phase, view.steps[0].staged, view.steps[0].applying) == (
        "running",
        "applying",
        3,
        3,
    )
    assert view.in_progress == N
    rows = {r.node_id: r for r in service.devices()}
    assert rows["node-1"].state == "applying"


async def test_candidates_join_the_steps(parts: SimpleNamespace) -> None:
    _report(parts.registry, 1, NODE_SET, {"fwMainCur": 1.2})
    _report(parts.registry, 1, "app", {"cur": "envsensor@0.3.0"})
    _report(parts.registry, 2, NODE_SET, {"fwMainCur": 1.2})
    service = _service(parts)
    answer = service.candidates({"main": "1.2", "app": "envsensor@0.3.0"})
    by_id = {c.node_id: c for c in answer.items}
    assert not by_id["node-1"].eligible
    assert "already runs" in (by_id["node-1"].reason or "")
    assert by_id["node-2"].eligible, "it still needs the application"
    assert by_id["node-3"].eligible
