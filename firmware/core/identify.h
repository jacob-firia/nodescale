// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* identify — what a node does with the gateway's identify and reboot writes.
 *
 * Someone commissioning a site finds a node by its LED: the gateway writes
 * node.do_id true, the node shows the identify pattern until do_id is
 * written false, and the heartbeat comes back. The gateway reboots a node by
 * writing node.rebootTmo, a delay in seconds: the node takes the value,
 * sets the property back to 0 so the gateway reads it consumed, counts down
 * and resets. A countdown once started cannot be cancelled; a later write
 * starts nothing until it has run out.
 *
 * The node ticks identify_tick() once a period with the two properties; it
 * returns what to do, and the caller does it (the LED, the reset). A pure
 * header: every function is a total function of its arguments and the state
 * it is handed, so tests/test_identify.c compiles it on the host with no
 * stubs.
 */

#ifndef IDENTIFY_H
#define IDENTIFY_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
  bool identifying;              /* the identify pattern is showing */
  uint32_t reboot_countdown_ms;  /* 0: no reboot pending */
} identify_state_t;

typedef struct {
  bool start_identify;   /* show the identify pattern; the heartbeat steps aside */
  bool stop_identify;    /* bring the heartbeat back */
  bool reboot_scheduled; /* a countdown started this tick (for the log) */
  bool reboot_now;       /* the countdown ran out: reset the node */
} identify_actions_t;

/* One tick of @p period_ms. @p do_id is node.do_id; @p reboot_tmo points at
 * node.rebootTmo, which a started countdown sets back to 0. */
static inline identify_actions_t identify_tick(identify_state_t *s, bool do_id,
                                               uint16_t *reboot_tmo, uint32_t period_ms)
{
  identify_actions_t a = { false, false, false, false };

  if (do_id != s->identifying) {
    s->identifying = do_id;
    a.start_identify = do_id;
    a.stop_identify = !do_id;
  }

  if (*reboot_tmo > 0 && s->reboot_countdown_ms == 0) {
    s->reboot_countdown_ms = (uint32_t)*reboot_tmo * 1000U;
    *reboot_tmo = 0;
    a.reboot_scheduled = true;
  } else if (s->reboot_countdown_ms > 0) {
    if (s->reboot_countdown_ms <= period_ms) {
      s->reboot_countdown_ms = 0;
      a.reboot_now = true;
    } else {
      s->reboot_countdown_ms -= period_ms;
    }
  }
  return a;
}

#endif /* IDENTIFY_H */
