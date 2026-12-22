// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* thread_rejoin — when a node a commissioner admitted asks to be admitted again.
 *
 * A node a commissioner admitted keeps that network and rejoins it at every
 * start. If the gateway forms a new network (a new key, new PAN IDs), the node
 * never hears its old one again. So when the node has heard nothing from the
 * gateway for a long time, it asks a commissioner, now and then, to admit it
 * again, and between asks it stays on the old network.
 *
 * The signal is the gateway itself, not the node's attachment: two old nodes
 * in range of each other form a partition and look attached, gateway or not.
 * The caller reports each datagram that can only be the gateway's
 * (thread_rejoin_heard): its advertisement, which it sends to every node
 * every few seconds to a minute, or any other datagram from the address the
 * advertisements come from. The clock runs from the last one, and the first
 * one heard again stops the asking at once.
 *
 * An ask is a joiner attempt. It admits the node only to a commissioner that
 * holds the node's joining code (EC-JPAKE: no one without the code can answer),
 * as the node was admitted the first time, and only while a person has opened
 * that commissioner's add window. The caller keeps a copy of the old network
 * until the node is on a network again:
 *
 *   - no commissioner admits it: the old network goes back at once;
 *   - one admits it: the node attaches to the new network, and the old copy
 *     goes once the node hears the gateway there (THREAD_REJOIN_CONFIRM_MS,
 *     else the old network goes back);
 *   - the old gateway comes back: the node hears it, and nothing more is asked.
 *
 * The times, and why:
 *
 *   THREAD_REJOIN_AFTER_MS, 20 minutes: no datagram from the gateway this long
 *   before the first ask. A gateway reboot or a software update stops its
 *   advertisements for a few minutes; twenty is well past that.
 *
 *   THREAD_REJOIN_FIRST_SPREAD_MS, 5 minutes: the first ask comes a random
 *   part of this after the limit, so the nodes of a site, which all lost the
 *   gateway at once, leave their mesh one by one, not together.
 *
 *   THREAD_REJOIN_EVERY_MS, 5 minutes (4 to 6, random): the spacing of the
 *   asks for the first THREAD_REJOIN_BURST_MS (2 hours) of asking. An add
 *   window is 10 minutes by default, so one opened then admits every node
 *   that asks in it.
 *
 *   THREAD_REJOIN_SLOW_MS, 30 minutes (25 to 35, random): the spacing after
 *   that. Each ask writes the node's stored network twice, each write also
 *   deleting and importing its two keys, and its copy once: about 700 bytes.
 *   At one ask every 5 minutes for good, that wears its 40 KB NVM3 out in
 *   four to five years, so after two hours it asks less often (decades). A
 *   node added later needs an add window of 36 minutes or more.
 *
 *   THREAD_REJOIN_CONFIRM_MS, 5 minutes: an admitted node that has not heard
 *   the gateway on the new network this long goes back to the old one. An
 *   attach takes seconds, and the gateway advertises at least once a minute.
 *
 * A pure header, every function a total function of its arguments (the
 * random draws come in), so the host tests compile it as it is
 * (tests/test_thread_rejoin.c). The caller (the Thread coprocessor's
 * svc_net.c) does what each action says.
 */

#ifndef THREAD_REJOIN_H
#define THREAD_REJOIN_H

#include <stdbool.h>
#include <stdint.h>

#define THREAD_REJOIN_MIN_MS          (60U * 1000U)
#define THREAD_REJOIN_AFTER_MS        (20U * THREAD_REJOIN_MIN_MS)
#define THREAD_REJOIN_FIRST_SPREAD_MS (5U * THREAD_REJOIN_MIN_MS)
#define THREAD_REJOIN_EVERY_MS        (5U * THREAD_REJOIN_MIN_MS)
#define THREAD_REJOIN_BURST_MS        (120U * THREAD_REJOIN_MIN_MS)
#define THREAD_REJOIN_SLOW_MS         (30U * THREAD_REJOIN_MIN_MS)
#define THREAD_REJOIN_CONFIRM_MS      (5U * THREAD_REJOIN_MIN_MS)

typedef enum {
  THREAD_REJOIN_NONE,      // nothing to do
  THREAD_REJOIN_ASK,       // keep a copy of the old network, then start a joiner attempt
  THREAD_REJOIN_RESTORE,   // put the old network back from the copy, drop the copy, attach
  THREAD_REJOIN_DROP_OLD,  // on the new network: the old copy goes
} thread_rejoin_action_t;

typedef enum {
  THREAD_REJOIN_IDLE,        // on the old network's dataset; no copy held
  THREAD_REJOIN_ASKING,      // a joiner attempt runs; the copy is held
  THREAD_REJOIN_CONFIRMING,  // admitted, on the new network's dataset; the copy is held
} thread_rejoin_phase_t;

typedef struct {
  thread_rejoin_phase_t phase;
  uint64_t heard_ms;         // the last datagram from the gateway, or the start
  uint64_t asking_since_ms;  // the first ask of this quiet spell; 0: none scheduled
  uint64_t next_ask_ms;      // 0: no ask scheduled
  uint64_t confirm_by_ms;    // CONFIRMING: back to the old network at this time
} thread_rejoin_t;

/* At a start: the clock runs from @p now (never 0). */
static inline void thread_rejoin_init(thread_rejoin_t *r, uint64_t now)
{
  r->phase = THREAD_REJOIN_IDLE;
  r->heard_ms = now;
  r->asking_since_ms = 0;
  r->next_ask_ms = 0;
  r->confirm_by_ms = 0;
}

/* At a start that found the new network's dataset beside the old copy (a
 * reset while confirming): go on confirming from @p now. */
static inline void thread_rejoin_init_confirming(thread_rejoin_t *r, uint64_t now)
{
  thread_rejoin_init(r, now);
  r->phase = THREAD_REJOIN_CONFIRMING;
  r->confirm_by_ms = now + THREAD_REJOIN_CONFIRM_MS;
}

/* A datagram from the gateway. Stops the asking; on the new network, the old
 * copy goes. */
static inline thread_rejoin_action_t thread_rejoin_heard(thread_rejoin_t *r, uint64_t now)
{
  r->heard_ms = now;
  r->asking_since_ms = 0;
  r->next_ask_ms = 0;
  if (r->phase == THREAD_REJOIN_CONFIRMING) {
    r->phase = THREAD_REJOIN_IDLE;
    return THREAD_REJOIN_DROP_OLD;
  }
  return THREAD_REJOIN_NONE;   // ASKING: the attempt's end puts the old network back
}

/* The spacing after an ask made @p asking_for into the quiet spell. */
static inline uint64_t thread_rejoin_spacing(uint64_t asking_for, uint32_t rnd)
{
  if (asking_for < THREAD_REJOIN_BURST_MS) {
    return THREAD_REJOIN_EVERY_MS - THREAD_REJOIN_MIN_MS + rnd % (2U * THREAD_REJOIN_MIN_MS + 1U);
  }
  return THREAD_REJOIN_SLOW_MS - 5U * THREAD_REJOIN_MIN_MS + rnd % (10U * THREAD_REJOIN_MIN_MS + 1U);
}

/* The periodic look. @p now never 0; @p rnd a fresh random draw. */
static inline thread_rejoin_action_t thread_rejoin_tick(thread_rejoin_t *r, uint64_t now, uint32_t rnd)
{
  switch (r->phase) {
    case THREAD_REJOIN_ASKING:
      return THREAD_REJOIN_NONE;   // thread_rejoin_result ends it
    case THREAD_REJOIN_CONFIRMING:
      if (now < r->confirm_by_ms) {
        return THREAD_REJOIN_NONE;
      }
      r->phase = THREAD_REJOIN_IDLE;
      if (r->next_ask_ms != 0) {
        r->next_ask_ms = now + thread_rejoin_spacing(now - r->asking_since_ms, rnd);
      }
      return THREAD_REJOIN_RESTORE;
    case THREAD_REJOIN_IDLE:
      break;
  }
  if (now - r->heard_ms < THREAD_REJOIN_AFTER_MS) {
    return THREAD_REJOIN_NONE;
  }
  if (r->next_ask_ms == 0) {
    r->next_ask_ms = r->heard_ms + THREAD_REJOIN_AFTER_MS + rnd % THREAD_REJOIN_FIRST_SPREAD_MS;
    r->asking_since_ms = r->next_ask_ms;
  }
  if (now < r->next_ask_ms) {
    return THREAD_REJOIN_NONE;
  }
  r->phase = THREAD_REJOIN_ASKING;
  r->next_ask_ms = now + thread_rejoin_spacing(now - r->asking_since_ms, rnd);
  return THREAD_REJOIN_ASK;
}

/* A joiner attempt's end (or one that did not start: @p admitted false). */
static inline thread_rejoin_action_t thread_rejoin_result(thread_rejoin_t *r, uint64_t now, bool admitted)
{
  if (r->phase != THREAD_REJOIN_ASKING) {
    return THREAD_REJOIN_NONE;
  }
  if (admitted) {
    r->phase = THREAD_REJOIN_CONFIRMING;
    r->confirm_by_ms = now + THREAD_REJOIN_CONFIRM_MS;
    return THREAD_REJOIN_NONE;
  }
  r->phase = THREAD_REJOIN_IDLE;
  return THREAD_REJOIN_RESTORE;
}

/* Whether the caller holds the old network's copy. */
static inline bool thread_rejoin_holds_old(const thread_rejoin_t *r)
{
  return r->phase != THREAD_REJOIN_IDLE;
}

/* Whether the caller looks now (thread_rejoin_heard, thread_rejoin_tick).
 * @p started: Thread started (not stopped by the host); @p on_old: the node is
 * on its admitted network's dataset (attaching or attached). Never while
 * stopped, which keeps an admission being confirmed as it is until the next
 * start, and never while the node joins as one with no network. */
static inline bool thread_rejoin_looks(const thread_rejoin_t *r, bool started, bool on_old)
{
  return started && (on_old || thread_rejoin_holds_old(r));
}

/* Thread stopped (the host's `ot_stop`). An ask running ends with the old
 * network put back (RESTORE, without attaching: Thread stays off); an
 * admission being confirmed stays, its new network kept for the next start
 * (thread_rejoin_looks says no look while stopped). */
static inline thread_rejoin_action_t thread_rejoin_stopping(thread_rejoin_t *r)
{
  if (r->phase != THREAD_REJOIN_ASKING) {
    return THREAD_REJOIN_NONE;
  }
  r->phase = THREAD_REJOIN_IDLE;
  return THREAD_REJOIN_RESTORE;
}

/* Thread started (the host's `ot_start`, which it sends again after every
 * reset of either chip). @p typed: with a dataset of its own, which replaces
 * the admitted network, so the old copy goes back first and is dropped. An ask
 * running ends as at a stop; an admission being confirmed goes on on the new
 * network, its clocks from @p now. */
static inline thread_rejoin_action_t thread_rejoin_starting(thread_rejoin_t *r, uint64_t now, bool typed)
{
  if (r->phase == THREAD_REJOIN_CONFIRMING && !typed) {
    // Every clock from the start, as at thread_rejoin_init: the confirm window,
    // and the gateway clock should the old network come back after it.
    r->confirm_by_ms = now + THREAD_REJOIN_CONFIRM_MS;
    r->heard_ms = now;
    r->asking_since_ms = 0;
    r->next_ask_ms = 0;
    return THREAD_REJOIN_NONE;
  }
  bool held = thread_rejoin_holds_old(r);
  thread_rejoin_init(r, now);
  return held ? THREAD_REJOIN_RESTORE : THREAD_REJOIN_NONE;
}

/* An ask that could not be made (the copy not kept, or the dataset not
 * changed): the node stays on the old network, the next ask on schedule. */
static inline void thread_rejoin_cancel(thread_rejoin_t *r)
{
  if (r->phase == THREAD_REJOIN_ASKING) {
    r->phase = THREAD_REJOIN_IDLE;
  }
}

#endif /* THREAD_REJOIN_H */
