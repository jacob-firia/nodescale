# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Server-side STUCK judgment for an unconverged property.

A write that has not converged is ordinary — it rides every poll until the device
echoes it. STUCK is the gateway saying that has now gone on too long to be
ordinary, and it is computed **here, once**, so the chip, the event, the fleet
endpoint and ``ot``'s exit codes all agree instead of each deriving its own
threshold.

Three things about the predicate are deliberate:

**It requires ``online``.** A pending write to an offline device is not stuck, it
is waiting for the radio, and it will be delivered the moment the device comes
back. Colouring it red would train operators to ignore red.

**It is persistent-only.** A one-shot is a statement about now; it fails fast on
a missed poll and has its own error path (``ONE_SHOT_UNDELIVERED_MESSAGE``). It
never rides a second poll, so "has been riding too long" is not a question that
can be asked about it.

**The threshold is a multiple of the poll interval, not a number of seconds.**
The neighbouring signals are counted in polls — a device is declared offline
after ``MAX_FAILED_POLLS`` (3) consecutive failures, i.e. ~3 poll intervals of
silence. Fixing STUCK at a wall-clock constant would silently reorder the two the
first time an operator changed the poll rate: at a 10s poll, a 120s STUCK
threshold would fire *after* the device had already been called offline, and the
state would be unreachable. Expressed as a multiple, the relationship holds at
any poll rate.

That ordering is worth seeing whole, because STUCK is the *second* thing an
operator sees when a device goes quiet, not the first:

    1 poll cycle   freshness quality goes good -> stale   (rules/freshness.py)
    2 poll cycles  the pending write goes stuck           (here)
    3 poll cycles  the device goes offline; stuck clears  (MAX_FAILED_POLLS)

So a node dying silently shows red for one cycle before it turns grey. That is
honest — for that one cycle the gateway genuinely cannot tell a device that is
refusing from one that has gone away — but it is the reason the copy for
``timeout`` must not claim the device rejected anything.
"""

from __future__ import annotations

StuckReason = str
"""``timeout``, ``refused``, or ``refused: code N`` for a node application's refusal."""

# STUCK is "pending and online and age > ~2 x poll interval". Kept as a multiplier of
# the poll interval rather than as seconds -- see the module docstring for why.
STUCK_POLL_INTERVALS = 2.0


def compute_stuck(
    *,
    is_pending: bool,
    is_online: bool,
    is_persistent: bool,
    seconds_pending: float | None,
    poll_interval_sec: float,
    was_refused: bool = False,
    app_refused_code: int | None = None,
) -> tuple[bool, StuckReason | None]:
    """Judge one property. Returns ``(stuck, reason)``; reason is None unless stuck.

    ``seconds_pending`` is the age of the current episode, derived from the
    episode's single ``queued_at`` — a retry does not restart it, which is
    what stops an operator from hiding a stuck device by pressing Apply again.
    ``None`` means the age is unknown, which is never enough to call something
    stuck.

    ``was_refused`` comes from the sync state's refusal tag: the device answered the
    poll and declined the write, rather than not answering at all. It only
    changes the *reason*, never whether the property is stuck — a refusal one
    poll ago is not yet a problem, and firmware may accept the same value on the
    next poll.

    ``app_refused_code`` is a node's application refusing the write
    (``app.wrRefused``). Unlike a CoAP refusal it is a verdict on the value,
    not on one send, so it is stuck at once, with the code as its reason
    (``refused: code 2``), however young the episode.
    """
    if not (is_pending and is_online and is_persistent):
        return False, None
    if app_refused_code is not None:
        return True, f"refused: code {app_refused_code}"
    if seconds_pending is None:
        return False, None
    if poll_interval_sec <= 0:
        # A non-positive interval makes the threshold meaningless; refuse to
        # judge rather than declaring everything stuck against a zero threshold.
        return False, None
    if seconds_pending <= STUCK_POLL_INTERVALS * poll_interval_sec:
        return False, None
    return True, ("refused" if was_refused else "timeout")
