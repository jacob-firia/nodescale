// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* hold_plan: when a crash-looping application gives way to its safe hold
 * (AppPartitions.md 10.4), and when it is given another run.
 *
 * The rule: the application's fifth failure in a row (main.py raised,
 * returned or hung; a heap-low restart is not one, nor a failure on trial or
 * during an install, which the bundle manager handles) starts the safe hold
 * in its place. Every hour the hold gives the application a fresh run, its
 * count in a row starting again: five more failures and the hold is back,
 * each retry counted (app.holdTry). The loop is over, and forgotten, when the
 * application runs HOLD_CLEAN_S without a failure, or at an install, `app
 * restart` or a new goal. Nothing is kept across a reboot: the application
 * gets a fresh run there too.
 *
 * Policy only, with no clock and no VM, so the host tests drive it second by
 * second (core/tests/test_hold_plan.c). supervisor.c calls it on AppMain: at
 * each failure it counts, and once a second.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#define HOLD_AFTER_FAILURES 5u    // failures in a row that start the hold
#define HOLD_RETRY_S        3600u // the hold gives the application another run this often
#define HOLD_CLEAN_S        600u  // the application running this long ends the loop

typedef struct {
  uint8_t in_row;    // the application's failures in a row since its last start from the hold, or clean run
  bool holding;      // the hold runs in the application's place
  uint32_t hold_s;   // seconds the hold has held since it took over, or since the last retry
  uint32_t clean_s;  // seconds the application has run since its last failure
  uint16_t tries;    // runs the hold has given the application in this loop (app.holdTry)
} hold_plan_t;

/** A failure of what ran: the application's when @p hold_ran is false.
 *  @return true when the next start is to be the hold (after the
 *  supervisor's usual backoff). */
static inline bool hold_plan_failed(hold_plan_t *p, bool hold_ran)
{
  p->clean_s = 0;
  if (hold_ran || p->holding) {
    return false;   // the hold's own failure, or the application run with no hold to start
  }
  if (++p->in_row < HOLD_AFTER_FAILURES) {
    return false;
  }
  p->in_row = 0;
  p->holding = true;
  p->hold_s = 0;
  return true;
}

/** One second. @p app_running: the application (not the hold) runs.
 *  @p may_restart: nothing else owns a restart now (no install, trial, app
 *  stop or REPL). @return true when the hour is up and the application is to
 *  be started again in the hold's place. */
static inline bool hold_plan_second(hold_plan_t *p, bool app_running, bool may_restart)
{
  if (app_running && !p->holding) {
    if (p->clean_s < HOLD_CLEAN_S && ++p->clean_s == HOLD_CLEAN_S) {
      memset(p, 0, sizeof *p);   // it runs: the loop is over
      p->clean_s = HOLD_CLEAN_S;
    }
    return false;
  }
  if (!p->holding) {
    return false;
  }
  if (p->hold_s < HOLD_RETRY_S) {
    p->hold_s++;
  }
  if (p->hold_s < HOLD_RETRY_S || !may_restart) {
    return false;
  }
  p->holding = false;
  p->hold_s = 0;
  p->in_row = 0;
  p->clean_s = 0;
  if (p->tries < UINT16_MAX) {
    p->tries++;
  }
  return true;
}

/** The core asked for the hold and the application started instead: there
 *  is no hold that passes its check. The application is restarted as it was
 *  before the rule, so this is no loop: five more failures ask again. */
static inline void hold_plan_no_hold(hold_plan_t *p)
{
  p->holding = false;
  p->hold_s = 0;
  p->in_row = 0;
}

/** An install, `app restart`, `app rollback` or a new goal: the loop is
 *  forgotten. */
static inline void hold_plan_reset(hold_plan_t *p)
{
  memset(p, 0, sizeof *p);
}

/** The core asks _boot.py for the hold in the application's place. */
static inline bool hold_plan_wanted(const hold_plan_t *p)
{
  return p->holding;
}

/** A crash loop, held or being retried: app.err APP_ERR_CRASH_LOOP. */
static inline bool hold_plan_looping(const hold_plan_t *p)
{
  return p->holding || p->tries != 0;
}
