// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The trial (firmware/node/trial_plan.h), second by second: ready() in time
// and then the trial's seconds again with no failure pass it; a failure
// before or after ready() fails it; a power loss starts it again, three
// times at most for one trial, before ready() or after; a reset after the
// pass's rename ends it passed, never tried again; and an image other than
// the trial's, running, fails it.

#include <assert.h>
#include <stdio.h>

#include "heap_guard.h"
#include "trial_plan.h"

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

// A trial of @p trial_s seconds whose main.py calls ready() at @p ready_s
// (none when negative) and fails at @p fail_s (never when negative): the
// verdict, and the second it came.
static trial_t run(uint32_t trial_s, int ready_s, int fail_s, uint32_t *at_s)
{
  for (uint32_t s = 1; s < 10 * trial_s + 20; s++) {
    bool ready = ready_s >= 0 && (int)s >= ready_s;
    bool ended = fail_s >= 0 && (int)s >= fail_s;
    uint64_t quiet = ready ? (uint64_t)(s - (uint32_t)ready_s) * 1000u : 0;
    trial_t t = trial_check((uint64_t)s * 1000u, quiet, ready, true, ended, false, trial_s);
    if (t != TRIAL_RUNS) {
      *at_s = s;
      return t;
    }
  }
  *at_s = 0;
  return TRIAL_RUNS;
}

static void ready_then_a_quiet_window_passes_and_not_before(void)
{
  uint32_t at;
  CHECK(run(60, 1, -1, &at) == TRIAL_PASSES && at == 61);
  CHECK(run(60, 59, -1, &at) == TRIAL_PASSES && at == 119);
  // ready() in its first second does not pass at once.
  CHECK(trial_check(1000, 0, true, true, false, false, 60) == TRIAL_RUNS);
}

static void a_crash_after_ready_fails_it(void)
{
  uint32_t at;
  // ready() at once, a crash 30 s on.
  CHECK(run(60, 1, 31, &at) == TRIAL_ENDED && at == 31);
  CHECK(run(60, 1, 60, &at) == TRIAL_ENDED && at == 60);
  // The last second of the window still counts.
  CHECK(trial_check(61000, 59999, true, true, true, false, 60) == TRIAL_ENDED);
}

static void a_crash_before_ready_and_no_ready_fail_it(void)
{
  uint32_t at;
  CHECK(run(60, -1, 10, &at) == TRIAL_ENDED && at == 10);
  CHECK(run(60, -1, -1, &at) == TRIAL_NO_READY && at == 61);
  CHECK(run(60, 62, -1, &at) == TRIAL_NO_READY && at == 61);
}

static void no_main_fails_after_its_grace(void)
{
  CHECK(trial_check(TRIAL_NO_MAIN_MS, 0, false, false, false, false, 60) == TRIAL_RUNS);
  CHECK(trial_check(TRIAL_NO_MAIN_MS + 1, 0, false, false, false, false, 60) == TRIAL_NO_MAIN);
  CHECK(trial_check(TRIAL_NO_MAIN_MS + 1, 0, false, true, false, false, 60) == TRIAL_RUNS);
}

// The heap guard beside a trial of @p trial_s seconds, ready() in its first
// second: a collection at @p low_s leaves the heap low, and one at
// @p recover_s (never when negative) shows it recovered. The guard is a model
// of supervisor.c's watch_heap() count, once a second, restarting the
// application past HEAP_LOW_S, which on trial is a failure (the restart
// backoff, which can only lengthen the count, left out). The verdict, and the
// second it came.
static trial_t run_heap(uint32_t trial_s, uint32_t low_s, int recover_s, uint32_t *at_s)
{
  uint32_t count = 0;   // watch_heap()'s s_heap_low_s
  bool failed = false;
  for (uint32_t s = 1; s < 1000; s++) {
    if (s == low_s) {
      count = 1;
    }
    if (recover_s >= 0 && s == (uint32_t)recover_s) {
      count = 0;
    }
    if (count != 0 && count++ > HEAP_LOW_S) {
      count = 0;
      failed = true;
    }
    trial_t t = trial_check((uint64_t)s * 1000u, (uint64_t)(s - 1u) * 1000u, true, true, failed, count != 0, trial_s);
    if (t != TRIAL_RUNS) {
      *at_s = s;
      return t;
    }
  }
  *at_s = 0;
  return TRIAL_RUNS;
}

// The guard needs HEAP_LOW_S from the collection that starts its count, more
// than a window of the default 60 s or of any shorter trial (the bundle
// allows 5): a pass that did not wait for it installed an application whose
// heap stayed low. The pass waits while the guard counts, so its restart
// fails the trial, and a heap that recovers lets it pass then.
static void a_low_heap_holds_the_pass_for_the_guards_verdict(void)
{
  uint32_t at;
  CHECK(HEAP_LOW_S >= 60u);
  CHECK(run_heap(60, 2, -1, &at) == TRIAL_ENDED && at == 2 + HEAP_LOW_S);
  CHECK(run_heap(30, 2, -1, &at) == TRIAL_ENDED && at == 2 + HEAP_LOW_S);
  CHECK(run_heap(5, 2, -1, &at) == TRIAL_ENDED && at == 2 + HEAP_LOW_S);
  CHECK(run_heap(60, 59, -1, &at) == TRIAL_ENDED && at == 59 + HEAP_LOW_S);
  CHECK(run_heap(5, 2, 20, &at) == TRIAL_PASSES && at == 20);
  CHECK(run_heap(60, 2, 20, &at) == TRIAL_PASSES && at == 61);
  // A low heap after the pass is the installed application's: the guard's
  // usual restart, nothing of the trial's.
  CHECK(run_heap(60, 62, -1, &at) == TRIAL_PASSES && at == 61);
}

// A trial's record across boots: a power loss before ready() or after it
// (the record does not say which, and need not) starts it again, three
// times; the fourth fails it, and so does any other reset.
static void power_losses_start_it_again_three_times(void)
{
  uint8_t powers = 0;
  for (int i = 0; i < 3; i++) {
    CHECK(trial_at_boot(true, powers, false) == TRIAL_GOES_ON);
    powers++;
  }
  CHECK(trial_at_boot(true, powers, false) == TRIAL_POWER_OUT);
  CHECK(trial_at_boot(false, 0, false) == TRIAL_WAS_RESET);
  CHECK(trial_at_boot(false, 2, false) == TRIAL_WAS_RESET);
  // Started again, the trial is a whole new one: ready() and the window.
  uint32_t at;
  CHECK(run(60, 5, -1, &at) == TRIAL_PASSES && at == 65);
}

// The record says the pass was made (written just before /apps/next becomes
// /apps/active): any reset after it, a watchdog's as much as a power loss's
// and however many came before, ends the trial passed: no reset fails an
// application already installed.
static void a_reset_after_the_pass_ends_it_passed(void)
{
  CHECK(trial_at_boot(false, 0, true) == TRIAL_PASSED_BEFORE);
  CHECK(trial_at_boot(true, 0, true) == TRIAL_PASSED_BEFORE);
  CHECK(trial_at_boot(true, TRIAL_POWER_RESTARTS, true) == TRIAL_PASSED_BEFORE);
  // The VM ends it as the application starts; never, and it fails late.
  CHECK(trial_gate(false, true, 0) == TRIAL_GATE_WAIT);
  CHECK(trial_gate(false, true, TRIAL_PASS_DUE_MS) == TRIAL_GATE_WAIT);
  CHECK(trial_gate(false, true, TRIAL_PASS_DUE_MS + 1) == TRIAL_GATE_PASS_LOST);
}

// On trial, the image failed its check and the copy came back: the trial
// fails at once (the copy is no image to install), whatever else is true.
static void another_image_running_fails_it(void)
{
  CHECK(trial_gate(true, false, 0) == TRIAL_GATE_OTHER);
  CHECK(trial_gate(true, true, 0) == TRIAL_GATE_OTHER);
  CHECK(trial_gate(false, false, 999999) == TRIAL_GATE_CHECK);
}

// The VM's pass and the core's failure, each on its own task: whichever
// claims the trial first ends it, and the other gives way, so the VM never
// renames a pass after the core has failed the trial, which would install
// an application reported failed.
static void a_pass_and_a_failure_never_both_end_it(void)
{
  volatile uint8_t c = TRIAL_CLAIM_NONE;
  CHECK(trial_claim(&c, TRIAL_CLAIM_FAIL, false));
  CHECK(!trial_claim(&c, TRIAL_CLAIM_PASS, false));   // the VM renames nothing
  CHECK(trial_claim(&c, TRIAL_CLAIM_FAIL, false));    // held: the failure goes on
  c = TRIAL_CLAIM_NONE;
  CHECK(trial_claim(&c, TRIAL_CLAIM_PASS, false));
  CHECK(!trial_claim(&c, TRIAL_CLAIM_FAIL, false));   // the core waits for the VM's answer
  CHECK(trial_claim(&c, TRIAL_CLAIM_FAIL, true));     // which was no rename: now it fails
}

int main(void)
{
  ready_then_a_quiet_window_passes_and_not_before();
  a_crash_after_ready_fails_it();
  a_crash_before_ready_and_no_ready_fail_it();
  no_main_fails_after_its_grace();
  a_low_heap_holds_the_pass_for_the_guards_verdict();
  power_losses_start_it_again_three_times();
  a_reset_after_the_pass_ends_it_passed();
  another_image_running_fails_it();
  a_pass_and_a_failure_never_both_end_it();
  printf("test_trial_plan: %d checks passed\n", s_checks);
  return 0;
}
