# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The multicast update service: any mix of kinds, by multicast alone, step by step.

An update runs one step per kind it carries, in the rollout's order: the fed
image targets, the self-applied one, then the application
(``rules/update_rules.py``), because the node has one slot and an application
lands on the core it was built for. Each step:

1. **Sends.** A campaign (``MfotaCampaignService``) enrolls the step's nodes and
   broadcasts the image. Sending ends by itself when every node has staged it,
   or when a pass goes by with no node gaining (the campaign's idle guard), or
   when the operator says apply now.
2. **Applies,** to the nodes that staged it and no others, with ``max_concurrent``
   in flight and the deepest first (a commit packet must cross a parent before
   that parent reboots), by the word that installs a staged image without
   fetching anything (``update_rules`` has which). A node is done when it reports
   the version, or failed when it reports an error or times out.
3. **Settles,** when every staged node is done or failed. The next step's
   enrollment waits for the nodes a main SoC commit rebooted, since a node is done
   only once it reports the new image, so it has rejoined.

There is no fallback. A node that did not stage, or failed its apply, leaves the
update not updated, with the reason, and takes no later step; the operator
sweeps those nodes into a new update once whatever stopped them is fixed. A node
that already runs a step's version passes through it.

The update holds its nodes against rollouts from start to end, and holds the
sender between its campaigns, so no other campaign starts. A gateway restart
leaves it paused; it never resumes on its own.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from src.core.devices.use_cases.commands.set_device_properties import set_device_properties
from src.core.firmware.constants import APP_PROCESSOR as APP
from src.core.firmware.constants import (
    COMMIT_REJOIN_TIMEOUT_SEC,
    DEFAULT_ROLLOUT_MAX_CONCURRENT,
    ORCHESTRATION_INTERVAL,
)
from src.core.firmware.rules import get_firmware_properties
from src.core.firmware.rules.image_targets import IMAGE_TARGETS
from src.core.mfota.entities import (
    ApplyRecord,
    CampaignStatus,
    NodeOutcome,
    NodeResult,
    NotUpdatedReason,
    PauseReason,
    StepPhase,
    Update,
    UpdatePauseReason,
    UpdateStatus,
    UpdateStep,
)
from src.core.mfota.rules import eligibility, progress
from src.core.mfota.rules.update_rules import Verdict, judge_apply, not_staged_reason, step_order, takes_step
from src.core.mfota.schemas import (
    MulticastCandidate,
    MulticastUpdateNode,
    MulticastUpdateStep,
    MulticastUpdateView,
    UpdateCandidatesResponse,
)
from src.core.mfota.use_cases.campaign_service import CampaignConflictError, CampaignError
from src.core.mfota.use_cases.fleet_reader import read_depths, read_node_facts
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.core.shared.clock import now, sleep
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.mfota.entities import NodeFacts
    from src.core.mfota.ports import RolloutMembershipPort, UpdateRepoPort
    from src.core.mfota.rules.eligibility import ReceiverRoles
    from src.core.mfota.use_cases.campaign_service import MfotaCampaignService
    from src.core.shared.ports import TaskSpawnerPort

log = logging.getLogger(__name__)


class ApplyPacing:
    """How many nodes apply at once, and how long each may take (the firmware settings'
    ``max_concurrent`` and ``commit_rejoin_timeout_sec``, whose defaults these are)."""

    def __init__(
        self, max_concurrent: int = DEFAULT_ROLLOUT_MAX_CONCURRENT, timeout_s: float = COMMIT_REJOIN_TIMEOUT_SEC
    ) -> None:
        self.max_concurrent = max(1, max_concurrent)
        self.timeout_s = timeout_s


class MulticastUpdateService:
    def __init__(
        self,
        *,
        repo: UpdateRepoPort,
        campaigns: MfotaCampaignService,
        rollouts: RolloutMembershipPort,
        spawner: TaskSpawnerPort,
        store: Any,
        node_registry: Any,
        mesh_service: Any,
        receiver_roles: ReceiverRoles,
        apply_pacing: Callable[[], ApplyPacing] = ApplyPacing,
    ) -> None:
        self._repo = repo
        self._campaigns = campaigns
        self._rollouts = rollouts
        self._spawner = spawner
        self._store = store
        self._node_registry = node_registry
        self._mesh_service = mesh_service
        self._receiver_roles = receiver_roles
        self._apply_pacing = apply_pacing
        self._update: Update | None = None
        self._task: asyncio.Task[Any] | None = None
        self._loop_gen = 0
        self._finished: Callable[[Update], None] | None = None

    # ─── lifecycle ──────────────────────────────────────────────────────

    def start(self) -> None:
        """Load the latest update. One that was running comes back paused, holding its nodes."""
        update = self._repo.load_latest()
        if update is not None and update.status is UpdateStatus.RUNNING:
            update.status = UpdateStatus.PAUSED
            update.pause_reason = UpdatePauseReason.GATEWAY_RESTART
            update.pause_detail = "The gateway restarted; resume to continue."
            self._repo.save(update)
            log.info("Multicast update %s restored paused after a gateway restart", update.update_id)
        if update is not None and update.is_active:
            self._campaigns.reserve(update.update_id)
        self._update = update

    async def stop_service(self) -> None:
        self._loop_gen += 1
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.wait({task})

    def on_finished(self, listener: Callable[[Update], None]) -> None:
        """Call ``listener`` when an update ends, done or cancelled."""
        self._finished = listener

    # ─── queries ────────────────────────────────────────────────────────

    def active_update_id(self) -> str | None:
        u = self._update
        return u.update_id if u is not None and u.is_active else None

    def held_node_ids(self) -> set[str]:
        """Nodes a Rollout must not touch: a live update's nodes still in it, and any campaign's."""
        held = self._campaigns.held_node_ids()
        u = self._update
        if u is not None and u.is_active:
            held |= set(u.remaining_ids)
        return held

    def candidates(self, targets: dict[str, str], mesh_id: str | None = None) -> UpdateCandidatesResponse:
        steps = self._steps(targets)
        meshes = self._campaigns.meshes()
        mesh = mesh_id or (meshes[0].id if meshes else None)
        if mesh is None:
            raise CampaignError("The gateway runs no mesh to send on")
        in_rollout = self._rollouts.get_active_node_ids()
        by_step = [
            {
                f.node_id: eligibility.assess(
                    f,
                    processor=processor,
                    version=version,
                    in_rollout=f.node_id in in_rollout,
                    receiver_roles=self._receiver_roles,
                    mesh_id=mesh,
                    signed=signed,
                )
                for f in read_node_facts(store=self._store, node_registry=self._node_registry, processor=processor)
            }
            for processor, version, signed in ((p, v, self._campaigns.sends_signed(p, v)) for p, v in steps)
        ]
        items = [_combine([assessed[w] for assessed in by_step]) for w in by_step[0]]
        items.sort(key=lambda c: (not c.eligible, not c.selectable, c.name))
        return UpdateCandidatesResponse(targets=dict(steps), mesh_id=mesh, meshes=meshes, items=items)

    def status(self) -> MulticastUpdateView | None:
        u = self._update
        if u is None:
            return None
        counts = dict.fromkeys(NodeOutcome, 0)
        for r in u.results.values():
            counts[r.outcome] += 1
        return MulticastUpdateView(
            update_id=u.update_id,
            status=u.status.value,
            pause_reason=u.pause_reason.value if u.status is UpdateStatus.PAUSED and u.pause_reason else None,
            pause_detail=u.pause_detail if u.status is UpdateStatus.PAUSED else None,
            mesh_id=u.mesh_id,
            targets=u.targets(),
            created_by=u.created_by,
            created_at=u.created_at,
            ended_at=u.ended_at,
            nodes=len(u.node_ids),
            step_index=u.step_index,
            steps=[_step_view(s) for s in u.steps],
            updated=counts[NodeOutcome.UPDATED],
            not_updated=counts[NodeOutcome.NOT_UPDATED],
            in_progress=len(u.remaining_ids) if u.is_active else 0,
            summary=_summary(u),
        )

    def devices(self) -> list[MulticastUpdateNode]:
        u = self._update
        if u is None:
            return []
        step = u.current_step if u.is_active else None
        live: dict[str, NodeFacts] = {}
        if step is not None:
            live = {f.node_id: f for f in self._facts(step.processor, u.remaining_ids)}
        names = {f.node_id: f for f in self._facts(APP, u.node_ids)}
        rows = []
        for w in u.node_ids:
            base = names.get(w)
            who = _Who(w, base.name, base.online) if base is not None else _Who(w, w, online=False)
            result = u.results.get(w)
            if result is not None:
                rows.append(_result_row(who, result))
            elif step is None:
                rows.append(_row(who, None, "waiting", "Waiting"))
            else:
                rows.append(_live_row(who, step, live.get(w)))
        rows.sort(key=lambda r: r.name)
        return rows

    # ─── commands ───────────────────────────────────────────────────────

    def start_update(
        self,
        *,
        update_id: str,
        targets: dict[str, str],
        node_ids: list[str],
        created_by: str,
        mesh_id: str | None = None,
    ) -> Update:
        """Validate the update, record it, and start its first step in the update's task."""
        if self._update is not None and self._update.is_active:
            raise CampaignConflictError(
                f"Update {self._update.update_id} is still {self._update.status.value}; cancel it first"
            )
        if self._campaigns.active_campaign_id() is not None:
            raise CampaignConflictError("A multicast campaign is running; stop it first")
        steps = self._steps(targets)
        if not node_ids:
            raise CampaignError("Choose at least one node to update")
        in_rollout = sorted(set(node_ids) & self._rollouts.get_active_node_ids())
        if in_rollout:
            raise CampaignConflictError(f"In an active rollout: {', '.join(in_rollout)}")
        mesh = mesh_id or self._default_mesh()
        for processor, version in steps:
            self._campaigns.check_image(processor, version, mesh)
        update = Update(
            update_id=update_id,
            mesh_id=mesh,
            node_ids=list(dict.fromkeys(node_ids)),
            steps=[UpdateStep(processor=p, version=v) for p, v in steps],
            created_by=created_by,
            created_at=now(),
        )
        self._repo.save(update)
        self._update = update
        self._campaigns.reserve(update_id)
        self._spawn()
        log.info(
            "Multicast update %s started on %s: %s to %d node(s)",
            update_id, mesh, ", ".join(f"{p} {v}" for p, v in steps), len(update.node_ids),
        )  # fmt: skip
        return update

    def pause(self) -> Update:
        u = self._require(UpdateStatus.RUNNING)
        step = u.current_step
        if step is not None and step.phase is StepPhase.SENDING:
            c = self._campaigns.campaign()
            if c is not None and c.campaign_id == step.campaign_id and c.status is CampaignStatus.RUNNING:
                self._campaigns.pause()
        self._pause(u, UpdatePauseReason.OPERATOR, None)
        return u

    def resume(self) -> Update:
        u = self._require(UpdateStatus.PAUSED)
        step = u.current_step
        if step is not None and step.phase is StepPhase.SENDING:
            c = self._campaigns.campaign()
            if c is not None and c.campaign_id == step.campaign_id and c.status is CampaignStatus.PAUSED:
                self._campaigns.resume()
        u.status, u.pause_reason, u.pause_detail = UpdateStatus.RUNNING, None, None
        self._repo.save(u)
        self._spawn()
        return u

    def apply_now(self) -> Update:
        """End the current step's sending; its nodes that have staged apply now."""
        u = self._update
        if u is None or not u.is_active:
            raise CampaignError("No update is running or paused")
        step = u.current_step
        if step is None or step.phase is not StepPhase.SENDING:
            raise CampaignError("The update is not sending")
        self._stop_campaign(step)
        return u

    def cancel(self) -> Update:
        """End the update. Nodes it has not finished with are not updated; applies already
        written run their course on the node."""
        u = self._update
        if u is None or not u.is_active:
            raise CampaignError("No update is running or paused")
        step = u.current_step
        if step is not None and step.phase is StepPhase.SENDING:
            self._stop_campaign(step)
        for w in u.remaining_ids:
            u.results[w] = NodeResult(
                outcome=NodeOutcome.NOT_UPDATED,
                step=step.processor if step is not None else None,
                reason=NotUpdatedReason.CANCELLED,
                detail="the update was cancelled",
            )
        self._end(u, UpdateStatus.CANCELLED)
        return u

    # ─── the loop ───────────────────────────────────────────────────────

    def _spawn(self) -> None:
        self._loop_gen += 1
        u = self._update
        if u is not None:
            self._task = self._spawner.spawn(self._run(u, self._loop_gen), name=f"mfota-update-{u.update_id[:8]}")

    async def _run(self, update: Update, gen: int) -> None:
        try:
            while self._loop_gen == gen and update.status is UpdateStatus.RUNNING:
                await self.tick()
                if self._loop_gen != gen or update.status is not UpdateStatus.RUNNING:
                    return
                await sleep(ORCHESTRATION_INTERVAL)
        except Exception as exc:
            if self._loop_gen == gen and update.status is UpdateStatus.RUNNING:
                self._pause(update, UpdatePauseReason.SENDER, f"The update failed: {exc!r}")
            raise

    async def tick(self) -> None:
        """One look at the update: move its current step on as far as the nodes allow."""
        u = self._update
        while u is not None and u.status is UpdateStatus.RUNNING:
            step = u.current_step
            if step is None:
                self._finish(u)
                return
            phase = step.phase
            if phase is StepPhase.PENDING:
                await self._begin(u, step)
            elif phase is StepPhase.SENDING:
                await self._watch_sending(u, step)
            elif phase is StepPhase.APPLYING:
                await self._apply(u, step)
            if step.phase in (StepPhase.DONE, StepPhase.SKIPPED):
                u.step_index += 1
                self._repo.save(u)
                continue
            if step.phase is phase:
                return

    async def _begin(self, u: Update, step: UpdateStep) -> None:
        facts = self._facts(step.processor, u.remaining_ids)
        members = [f.node_id for f in facts if takes_step(f, step.version)]
        step.started_at = now()
        if not members:
            step.phase, step.ended_at = StepPhase.SKIPPED, now()
            log.info("Multicast update %s: no node needs %s %s", u.update_id, step.processor, step.version)
            return
        step.node_ids = members
        step.campaign_id = f"{u.update_id}-{step.processor}"
        await self._campaigns.read_ahead({step.processor: step.version})
        try:
            self._campaigns.start_campaign(
                campaign_id=step.campaign_id,
                processor=step.processor,
                version=step.version,
                node_ids=members,
                created_by=u.created_by,
                mesh_id=u.mesh_id,
                owner=u.update_id,
            )
        except CampaignError as exc:
            step.campaign_id = None
            self._pause(u, UpdatePauseReason.SENDER, f"The {step.processor} step could not start: {exc}")
            return
        step.phase = StepPhase.SENDING
        self._repo.save(u)

    async def _watch_sending(self, u: Update, step: UpdateStep) -> None:
        c = self._campaigns.campaign()
        if c is None or c.campaign_id != step.campaign_id or c.status is CampaignStatus.STOPPED:
            await self._end_sending(u, step)
            return
        if c.status is CampaignStatus.PAUSED:
            if c.pause_reason in (PauseReason.IDLE_GUARD, PauseReason.ENROLLMENT_FAILED):
                self._stop_campaign(step)
                await self._end_sending(u, step)
            else:
                # The operator paused the campaign itself, or its sender failed:
                # the update waits with it, and resuming the update resumes it.
                reason = (
                    UpdatePauseReason.OPERATOR if c.pause_reason is PauseReason.OPERATOR else UpdatePauseReason.SENDER
                )
                self._pause(u, reason, c.pause_detail)
            return
        facts = self._facts(step.processor, step.node_ids)
        if facts and all(progress.is_staged(f, step.version) or takes_step(f, step.version) is False for f in facts):
            log.info("Multicast update %s: every node staged %s %s", u.update_id, step.processor, step.version)
            self._stop_campaign(step)
            await self._end_sending(u, step)

    async def _end_sending(self, u: Update, step: UpdateStep) -> None:
        """Sending is over: the staged nodes go on to apply, deepest first; the rest leave the update."""
        staged: list[str] = []
        for f in self._facts(step.processor, step.node_ids):
            if progress.is_staged(f, step.version) or not takes_step(f, step.version):
                staged.append(f.node_id)
                continue
            reason, detail, pct = not_staged_reason(f, step.version)
            u.results[f.node_id] = NodeResult(
                outcome=NodeOutcome.NOT_UPDATED, step=step.processor, reason=reason, detail=detail, pct=pct
            )
        depths = await self._depths(staged)
        staged.sort(key=lambda w: -(depths.get(w) or 0))
        step.staged_ids = staged
        step.phase, step.apply_started_at = StepPhase.APPLYING, now()
        self._repo.save(u)
        log.info(
            "Multicast update %s: %s %s staged on %d of %d node(s); applying",
            u.update_id, step.processor, step.version, len(staged), len(step.node_ids),
        )  # fmt: skip

    async def _apply(self, u: Update, step: UpdateStep) -> None:
        pacing = self._apply_pacing()
        settled = set(step.applied_ids) | set(step.failed_ids)
        pending = [w for w in step.staged_ids if w not in settled]
        facts = {f.node_id: f for f in self._facts(step.processor, pending)}
        at = now()
        since = step.apply_started_at or at
        in_flight = sum(1 for w in pending if w in step.applies)
        for w in pending:
            f = facts.get(w)
            if f is None:
                continue
            record = step.applies.get(w)
            j = judge_apply(f, step.version, record, at=at, since=since, timeout_s=pacing.timeout_s)
            if j.verdict in (Verdict.APPLIED, Verdict.FAILED, Verdict.TIMEOUT) and record is not None:
                in_flight -= 1
            if j.verdict is Verdict.APPLIED:
                step.applied_ids.append(w)
            elif j.verdict in (Verdict.FAILED, Verdict.TIMEOUT):
                step.failed_ids.append(w)
                u.results[w] = NodeResult(
                    outcome=NodeOutcome.NOT_UPDATED,
                    step=step.processor,
                    reason=NotUpdatedReason.APPLY_FAILED
                    if j.verdict is Verdict.FAILED
                    else NotUpdatedReason.APPLY_TIMEOUT,
                    detail=j.detail,
                )
                if IMAGE_TARGETS.applies_fed(step.processor) and record is not None:
                    await self._write(w, step.processor, 0.0, u.update_id)
                log.info(
                    "Multicast update %s: %s apply on %s %s (%s)",
                    u.update_id,
                    step.processor,
                    w,
                    j.verdict.value,
                    j.detail,
                )
            elif j.verdict is Verdict.DUE:
                if record is None and in_flight >= pacing.max_concurrent:
                    continue
                if await self._write(w, step.processor, _apply_value(step), u.update_id):
                    if record is None:
                        step.applies[w] = ApplyRecord(first_written_at=at, last_written_at=at)
                        in_flight += 1
                    else:
                        record.last_written_at, record.writes = at, record.writes + 1
        if all(w in step.applied_ids or w in step.failed_ids for w in step.staged_ids):
            step.phase, step.ended_at = StepPhase.DONE, now()
            log.info(
                "Multicast update %s: %s %s applied on %d, failed on %d",
                u.update_id, step.processor, step.version, len(step.applied_ids), len(step.failed_ids),
            )  # fmt: skip
        self._repo.save(u)

    # ─── helpers ────────────────────────────────────────────────────────

    def _finish(self, u: Update) -> None:
        for w in u.remaining_ids:
            u.results[w] = NodeResult(outcome=NodeOutcome.UPDATED)
        self._end(u, UpdateStatus.DONE)
        log.info(
            "Multicast update %s done: %d updated, %d not",
            u.update_id, len(u.node_ids) - len(u.not_updated_ids()), len(u.not_updated_ids()),
        )  # fmt: skip

    def _end(self, u: Update, status: UpdateStatus) -> None:
        self._loop_gen += 1
        u.status, u.pause_reason, u.pause_detail, u.ended_at = status, None, None, now()
        self._repo.save(u)
        self._campaigns.release(u.update_id)
        if self._finished is not None:
            try:
                self._finished(u)
            except Exception:
                log.exception("Multicast update %s: the finished listener raised", u.update_id)

    def _pause(self, u: Update, reason: UpdatePauseReason, detail: str | None) -> None:
        self._loop_gen += 1
        u.status, u.pause_reason, u.pause_detail = UpdateStatus.PAUSED, reason, detail
        self._repo.save(u)
        log.info("Multicast update %s paused (%s)", u.update_id, reason.value)

    def _stop_campaign(self, step: UpdateStep) -> None:
        c = self._campaigns.campaign()
        if c is not None and c.campaign_id == step.campaign_id and c.is_active:
            self._campaigns.stop()

    def _require(self, status: UpdateStatus) -> Update:
        u = self._update
        if u is None or u.status is not status:
            raise CampaignError(f"No update is {status.value}")
        return u

    def _steps(self, targets: dict[str, str]) -> list[tuple[str, str]]:
        try:
            steps = step_order(targets)
        except ValueError as exc:
            raise CampaignError(str(exc)) from exc
        if not steps:
            raise CampaignError("Choose an image or an application to send")
        return steps

    def _default_mesh(self) -> str:
        meshes = self._campaigns.meshes()
        if not meshes:
            raise CampaignError("The gateway runs no mesh to send on")
        return meshes[0].id

    def _facts(self, processor: str, node_ids: list[str]) -> list[NodeFacts]:
        return read_node_facts(
            store=self._store, node_registry=self._node_registry, processor=processor, node_ids=node_ids
        )

    async def _depths(self, node_ids: list[str]) -> dict[str, int]:
        if self._mesh_service is None or not node_ids:
            return {}
        try:
            return await read_depths(store=self._store, mesh_service=self._mesh_service, node_ids=node_ids)
        except Exception:  # noqa: BLE001 -- no topology means a flat apply wave, not a failed update
            log.debug("Topology unavailable for apply ordering; applying in a flat wave", exc_info=True)
            return {}

    async def _write(self, node_id: str, processor: str, value: float | str, update_id: str) -> bool:
        """Write one apply word (or a fed target's withdrawal); True if the gateway queued it."""
        feature, prop = _apply_word(processor)
        await sleep(0)
        try:
            result = set_device_properties(
                store=self._store,
                mesh_service=self._mesh_service,
                node_id=node_id,
                properties={feature: {prop: value}},
                source=(SourceKind.SYSTEM, SourceSubsystem.MFOTA),
                request_id=f"mfota-update:{update_id}",
            )
        except Exception:
            log.exception("%s.%s=%s write to %s raised", feature, prop, value, node_id)
            return False
        return result.status == "queued"


def _apply_word(processor: str) -> tuple[str, str]:
    """The property an apply writes: the bundle goal, or a processor's commit where it has
    one (the self-applied target), else its goal (a fed one)."""
    if processor == APP:
        return "app", "set"
    props = get_firmware_properties(processor)
    return NODE_SET, props.commit or props.target


def _apply_value(step: UpdateStep) -> float | str:
    return step.version if step.processor == APP else float(step.version)


def _combine(assessed: list[MulticastCandidate]) -> MulticastCandidate:
    """One node across every step: eligible if any step would enroll it by default,
    selectable if any step can take it, with the steps' reasons."""
    first = assessed[0]
    eligible = any(c.eligible for c in assessed)
    reasons = list(dict.fromkeys(c.reason for c in assessed if c.reason))
    return first.model_copy(
        update={
            "eligible": eligible,
            "selectable": any(c.selectable for c in assessed),
            "reason": None if eligible else ("; ".join(reasons) or None),
        }
    )


def _step_view(s: UpdateStep) -> MulticastUpdateStep:
    return MulticastUpdateStep(
        processor=s.processor,
        version=s.version,
        phase=s.phase.value,
        campaign_id=s.campaign_id,
        nodes=len(s.node_ids),
        staged=len(s.staged_ids),
        applying=sum(1 for w in s.applies if w not in s.applied_ids and w not in s.failed_ids),
        applied=len(s.applied_ids),
        failed=len(s.failed_ids),
        started_at=s.started_at,
        apply_started_at=s.apply_started_at,
        ended_at=s.ended_at,
    )


def _label(step: UpdateStep) -> str:
    """An image target's label and version ("<label> 1.3"), or a bundle's ("envsensor 0.3.3")."""
    if step.processor == APP:
        return step.version.replace("@", " ")
    target = IMAGE_TARGETS.get(step.processor)
    return f"{target.label if target is not None else step.processor.upper()} {step.version}"


def _nodes(n: int) -> str:
    return f"{n} node" if n == 1 else f"{n} nodes"


def _summary(u: Update) -> str:
    not_updated = len(u.not_updated_ids())
    if u.is_active:
        step = u.current_step
        if step is None:
            return "Finishing."
        where = f"step {u.step_index + 1} of {len(u.steps)}, {_label(step)}"
        lost = f"; {not_updated} not updated so far" if not_updated else ""
        match step.phase:
            case StepPhase.SENDING:
                return f"Sending {where} to {_nodes(len(step.node_ids))}{lost}."
            case StepPhase.APPLYING:
                done = len(step.applied_ids) + len(step.failed_ids)
                return f"Installing {where}: {done} of {len(step.staged_ids)} finished{lost}."
            case _:
                return f"Starting {where}{lost}."
    updated = len(u.node_ids) - not_updated
    verb = "Cancelled" if u.status is UpdateStatus.CANCELLED else "Done"
    return f"{verb}: {updated} of {_nodes(len(u.node_ids))} updated, {not_updated} not."


NodeState = Literal["waiting", "sending", "staged", "applying", "updated", "not_updated"]


@dataclass(frozen=True)
class _Who:
    node_id: str
    name: str
    online: bool


def _row(who: _Who, step: str | None, state: NodeState, label: str, pct: int | None = None) -> MulticastUpdateNode:
    return MulticastUpdateNode(
        node_id=who.node_id,
        name=who.name,
        online=who.online,
        step=step,
        state=state,
        state_label=label,
        pct=pct,
        reason=None,
        detail=None,
    )


def _result_row(who: _Who, r: NodeResult) -> MulticastUpdateNode:
    if r.outcome is NodeOutcome.UPDATED:
        return _row(who, None, "updated", "Updated")
    return MulticastUpdateNode(
        node_id=who.node_id,
        name=who.name,
        online=who.online,
        step=r.step,
        state="not_updated",
        state_label=f"Not updated: {r.detail}" if r.detail else "Not updated",
        pct=r.pct,
        reason=r.reason.value if r.reason else None,
        detail=r.detail,
    )


def _live_row(who: _Who, step: UpdateStep, f: NodeFacts | None) -> MulticastUpdateNode:
    w, p = who.node_id, step.processor
    if step.phase is StepPhase.PENDING or w not in step.node_ids:
        return _row(who, p, "waiting", "Waiting for its next step")
    if step.phase is StepPhase.SENDING:
        if f is None:
            return _row(who, p, "sending", "Enrolling")
        if progress.is_staged(f, step.version):
            return _row(who, p, "staged", "Staged", 100)
        pct = progress.pct_held(f, step.version)
        return _row(who, p, "sending", f"{progress.state_label(f, step.version)} · {pct} %", pct)
    if w in step.applied_ids:
        return _row(who, p, "waiting", "Applied; waiting for its next step")
    if w in step.applies:
        return _row(who, p, "applying", "Applying")
    return _row(who, p, "staged", "Staged; waiting to apply", 100)
