// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The crash-loop rule (firmware/node/hold_plan.h), second by second: when the
// safe hold takes the application's place, when it gives the application
// another run, and what ends the loop.

#include <assert.h>
#include <stdio.h>

#include "hold_plan.h"

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

// n seconds of the application running (or of the hold, when holding).
static int run(hold_plan_t *p, uint32_t n, bool app_running, bool may_restart)
{
  int retries = 0;
  for (uint32_t i = 0; i < n; i++) {
    retries += hold_plan_second(p, app_running && !p->holding, may_restart);
  }
  return retries;
}

static void four_failures_do_not_hold_and_the_fifth_does(void)
{
  hold_plan_t p;
  hold_plan_reset(&p);
  for (int i = 0; i < 4; i++) {
    CHECK(!hold_plan_failed(&p, false));
    run(&p, 30, true, true);
  }
  CHECK(!hold_plan_wanted(&p) && !hold_plan_looping(&p));
  CHECK(hold_plan_failed(&p, false));
  CHECK(hold_plan_wanted(&p) && hold_plan_looping(&p) && p.tries == 0);
}

static void a_clean_run_between_failures_starts_the_count_again(void)
{
  hold_plan_t p;
  hold_plan_reset(&p);
  for (int i = 0; i < 4; i++) {
    CHECK(!hold_plan_failed(&p, false));
  }
  run(&p, HOLD_CLEAN_S - 1, true, true);
  CHECK(hold_plan_failed(&p, false));   // 599 s is not clean enough
  hold_plan_reset(&p);
  for (int i = 0; i < 4; i++) {
    CHECK(!hold_plan_failed(&p, false));
  }
  run(&p, HOLD_CLEAN_S, true, true);
  for (int i = 0; i < 4; i++) {
    CHECK(!hold_plan_failed(&p, false));
  }
  CHECK(hold_plan_failed(&p, false));
}

static void the_hold_gives_the_application_a_run_every_hour(void)
{
  hold_plan_t p;
  hold_plan_reset(&p);
  for (int i = 0; i < 5; i++) {
    hold_plan_failed(&p, false);
  }
  CHECK(run(&p, HOLD_RETRY_S - 1, false, true) == 0 && hold_plan_wanted(&p));
  CHECK(run(&p, 1, false, true) == 1);
  CHECK(!hold_plan_wanted(&p) && hold_plan_looping(&p) && p.tries == 1);
  // A fresh run: four failures leave it running, the fifth holds again.
  for (int i = 0; i < 4; i++) {
    CHECK(!hold_plan_failed(&p, false));
    CHECK(run(&p, 20, true, true) == 0);
  }
  CHECK(hold_plan_failed(&p, false) && p.tries == 1);
  CHECK(run(&p, HOLD_RETRY_S, false, true) == 1 && p.tries == 2);
}

static void a_retry_that_runs_ends_the_loop(void)
{
  hold_plan_t p;
  hold_plan_reset(&p);
  for (int i = 0; i < 5; i++) {
    hold_plan_failed(&p, false);
  }
  CHECK(run(&p, HOLD_RETRY_S, false, true) == 1);
  CHECK(run(&p, HOLD_CLEAN_S - 1, true, true) == 0 && hold_plan_looping(&p));
  CHECK(run(&p, 1, true, true) == 0);
  CHECK(!hold_plan_looping(&p) && p.tries == 0 && p.in_row == 0);
  // And stays over: a later failure starts a new count from one.
  for (int i = 0; i < 4; i++) {
    CHECK(!hold_plan_failed(&p, false));
  }
}

static void the_holds_own_failures_never_count(void)
{
  hold_plan_t p;
  hold_plan_reset(&p);
  for (int i = 0; i < 5; i++) {
    hold_plan_failed(&p, false);
  }
  for (int i = 0; i < 20; i++) {
    CHECK(!hold_plan_failed(&p, true));
  }
  CHECK(hold_plan_wanted(&p) && p.tries == 0);
  // Nor do they before any loop: a hold that runs for want of an application.
  hold_plan_reset(&p);
  for (int i = 0; i < 20; i++) {
    CHECK(!hold_plan_failed(&p, true));
  }
  CHECK(!hold_plan_looping(&p));
}

static void no_retry_while_something_else_owns_the_restart(void)
{
  hold_plan_t p;
  hold_plan_reset(&p);
  for (int i = 0; i < 5; i++) {
    hold_plan_failed(&p, false);
  }
  CHECK(run(&p, HOLD_RETRY_S + 500, false, false) == 0 && hold_plan_wanted(&p));
  CHECK(run(&p, 1, false, true) == 1);   // at the first second it may
}

static void an_install_or_app_restart_forgets_the_loop(void)
{
  hold_plan_t p;
  hold_plan_reset(&p);
  for (int i = 0; i < 5; i++) {
    hold_plan_failed(&p, false);
  }
  run(&p, HOLD_RETRY_S, false, true);
  hold_plan_reset(&p);
  CHECK(!hold_plan_wanted(&p) && !hold_plan_looping(&p) && p.tries == 0);
}

static void a_hold_that_cannot_run_leaves_the_application_restarted(void)
{
  // The core wants the hold but _boot.py runs the application (no hold that
  // passes its check): no loop, no hourly restart of an application that
  // runs, and it counts clean time again.
  hold_plan_t p;
  hold_plan_reset(&p);
  for (int i = 0; i < 5; i++) {
    hold_plan_failed(&p, false);
  }
  hold_plan_no_hold(&p);
  CHECK(!hold_plan_wanted(&p) && !hold_plan_looping(&p));
  CHECK(run(&p, HOLD_RETRY_S, true, true) == 0);
  for (int i = 0; i < 4; i++) {
    CHECK(!hold_plan_failed(&p, false));
  }
  CHECK(hold_plan_failed(&p, false));   // five more ask again
}

static void tries_saturate(void)
{
  hold_plan_t p;
  hold_plan_reset(&p);
  p.tries = UINT16_MAX - 1;
  for (int k = 0; k < 3; k++) {
    for (int i = 0; i < 5; i++) {
      hold_plan_failed(&p, false);
    }
    run(&p, HOLD_RETRY_S, false, true);
  }
  CHECK(p.tries == UINT16_MAX);
}

int main(void)
{
  four_failures_do_not_hold_and_the_fifth_does();
  a_clean_run_between_failures_starts_the_count_again();
  the_hold_gives_the_application_a_run_every_hour();
  a_retry_that_runs_ends_the_loop();
  the_holds_own_failures_never_count();
  no_retry_while_something_else_owns_the_restart();
  an_install_or_app_restart_forgets_the_loop();
  a_hold_that_cannot_run_leaves_the_application_restarted();
  tries_saturate();
  printf("test_hold_plan: %d checks, 0 failed\n", s_checks);
  return 0;
}
