// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* trial_plan: when a newly installed application's trial passes or fails
 * (TheoryOfOps.md 5.8 item 2).
 *
 * The rule: main.py must call nodescale.sys.ready() within the bundle's trial
 * seconds, and then run that long again without a failure (main.py raising,
 * returning, hanging or being stopped, or a heap-low restart). Only then has
 * it passed; until then a failure, or a reset, returns to the rollback copy.
 * A low heap the guard is counting when the window ends holds the pass until
 * the guard restarts the application (a failure) or the heap recovers.
 * But a power loss (a power-on or brownout reset) is the supply's, not the
 * application's: the trial starts again at the next boot and the new
 * application is kept, TRIAL_POWER_RESTARTS times at most for one trial. An
 * application whose start-up draw browns the board out is the one to roll
 * back, so the next power loss after that fails the trial.
 *
 * Policy only, with no clock, no VM and no NV, so the host tests drive it
 * (core/tests/test_trial_plan.c). bundle_mgr.c calls it once a second during
 * a trial, and once at boot with a trial's record.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#define TRIAL_NO_MAIN_MS       5000u   // a trial start that never reaches main.py
#define TRIAL_POWER_RESTARTS   3u      // power losses one trial may start again after
#define TRIAL_PASS_DUE_MS      60000u  // for the VM to end a trial a reset cut short after its pass

typedef enum {
  TRIAL_RUNS,      // not decided yet
  TRIAL_PASSES,    // ready(), then the trial's seconds again with no failure
  TRIAL_ENDED,     // main.py failed (or was stopped), before ready() or after
  TRIAL_NO_MAIN,   // main.py never started
  TRIAL_NO_READY,  // no ready() within the trial's seconds
} trial_t;

/** A trial @p age_ms after its start, @p quiet_ms after ready() (when
 *  @p ready), with main.py @p started and @p ended (a failure, or stopped).
 *  @p heap_low: the heap guard is counting a low heap in the window
 *  (supervisor.c). It acts only after HEAP_LOW_S (heap_guard.h), longer
 *  than any window from the collection that starts its count, so the pass
 *  waits for its verdict: the guard's restart fails the trial (@p ended), a
 *  collection that recovers lets it pass. */
static inline trial_t trial_check(uint64_t age_ms, uint64_t quiet_ms, bool ready, bool started, bool ended,
                                  bool heap_low, uint32_t trial_s)
{
  uint64_t limit = (uint64_t)trial_s * 1000u;
  if (ended) {
    return TRIAL_ENDED;
  }
  if (ready) {
    return quiet_ms >= limit && !heap_low ? TRIAL_PASSES : TRIAL_RUNS;
  }
  if (!started && age_ms > TRIAL_NO_MAIN_MS) {
    return TRIAL_NO_MAIN;
  }
  return age_ms > limit ? TRIAL_NO_READY : TRIAL_RUNS;
}

typedef enum {
  TRIAL_GATE_CHECK,      // the trial as trial_check() says
  TRIAL_GATE_WAIT,       // passed before a reset: the VM ends it as it starts the application
  TRIAL_GATE_OTHER,      // another image runs (the trial's failed its check, the copy came back): it fails
  TRIAL_GATE_PASS_LOST,  // passed before a reset, and the VM never ended it: it fails
} trial_gate_t;

/** Before trial_check(), @p age_ms after the trial's VM start: whether
 *  @p other, an image other than the trial's, runs, and whether the pass is
 *  @p due, the rename made before a reset. The image on trial is the only
 *  one a pass may install. */
static inline trial_gate_t trial_gate(bool other, bool due, uint64_t age_ms)
{
  if (other) {
    return TRIAL_GATE_OTHER;
  }
  if (due) {
    return age_ms > TRIAL_PASS_DUE_MS ? TRIAL_GATE_PASS_LOST : TRIAL_GATE_WAIT;
  }
  return TRIAL_GATE_CHECK;
}

// Who ends a trial: the VM's rename of a pass, or the core's failure, each
// on its own task. The first to claim it does; the other gives way.
#define TRIAL_CLAIM_NONE  0u
#define TRIAL_CLAIM_PASS  1u   // the VM task, before its rename
#define TRIAL_CLAIM_FAIL  2u   // the event loop, before it fails the trial

/** @p who claims the trial in @p claim (atomic across tasks). True if it
 *  holds it now; a failure also when the VM's pass ended without a rename
 *  (@p pass_refused, its answer in). */
static inline bool trial_claim(volatile uint8_t *claim, uint8_t who, bool pass_refused)
{
  uint8_t none = TRIAL_CLAIM_NONE;
  if (__atomic_compare_exchange_n(claim, &none, who, false, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST)) {
    return true;
  }
  uint8_t held = __atomic_load_n(claim, __ATOMIC_SEQ_CST);
  return held == who || (who == TRIAL_CLAIM_FAIL && held == TRIAL_CLAIM_PASS && pass_refused);
}

typedef enum {
  TRIAL_PASSED_BEFORE,  // its pass was recorded before the rename: whatever the reset, it ends passed
  TRIAL_GOES_ON,    // a power loss: the trial starts again, one more counted
  TRIAL_POWER_OUT,  // a power loss past TRIAL_POWER_RESTARTS: it fails
  TRIAL_WAS_RESET,  // any other reset (watchdog, fault, a software reset): it fails
} trial_boot_t;

/** At boot with a trial's record: the reset was @p power (power-on or
 *  brownout, and nothing else latched with it), the trial has started
 *  again after @p powers power losses before, and its pass was recorded
 *  (@p passed, just before the rename). */
static inline trial_boot_t trial_at_boot(bool power, uint8_t powers, bool passed)
{
  if (passed) {
    return TRIAL_PASSED_BEFORE;
  }
  if (!power) {
    return TRIAL_WAS_RESET;
  }
  return powers < TRIAL_POWER_RESTARTS ? TRIAL_GOES_ON : TRIAL_POWER_OUT;
}
