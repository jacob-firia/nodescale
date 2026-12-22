// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* thread_rejoin_link — what the Thread coprocessor decides about asking again
 * (thread_rejoin.h) at each of its events: a start, a stop, a reset, a joiner
 * attempt's end, and the periodic look.
 *
 * The coprocessor's svc_net.c gathers the inputs (its link as a
 * thread_rejoin_view_t, what the start found left by a reset) and carries out
 * the action each function returns; every choice between them is made here, a
 * pure header the host tests drive through resets, stops and starts in any
 * order (tests/test_thread_rejoin.c).
 */

#ifndef THREAD_REJOIN_LINK_H
#define THREAD_REJOIN_LINK_H

#include <stdbool.h>
#include <stdint.h>

#include "thread_rejoin.h"

typedef enum {
  THREAD_REJOIN_LINK_STOPPED,     // Thread not started since the reset, or stopped by the host
  THREAD_REJOIN_LINK_JOINING,     // joining as a node with no network (a joiner, or a discovery by name)
  THREAD_REJOIN_LINK_ASKING,      // a joiner attempt that is an ask
  THREAD_REJOIN_LINK_ON_NETWORK,  // Thread on with the network it holds: attaching or attached
} thread_rejoin_link_t;

/* The coprocessor's own join state (svc_net.c's join_state_t takes these). */
typedef enum {
  THREAD_REJOIN_JOIN_IDLE,           // not started (or stopped)
  THREAD_REJOIN_JOIN_DISCOVERING,    // a discovery scan for the network's name
  THREAD_REJOIN_JOIN_COMMISSIONING,  // a joiner attempt
  THREAD_REJOIN_JOIN_ATTACHING,      // Thread enabled with a dataset: attaching or attached
} thread_rejoin_join_t;

/* The link as the decisions see it, from the join state. @p rejoining: the
 * joiner attempt running is an ask. */
static inline thread_rejoin_link_t thread_rejoin_link_of(thread_rejoin_join_t join, bool rejoining)
{
  switch (join) {
    case THREAD_REJOIN_JOIN_IDLE:
      return THREAD_REJOIN_LINK_STOPPED;
    case THREAD_REJOIN_JOIN_COMMISSIONING:
      return rejoining ? THREAD_REJOIN_LINK_ASKING : THREAD_REJOIN_LINK_JOINING;
    case THREAD_REJOIN_JOIN_ATTACHING:
      return THREAD_REJOIN_LINK_ON_NETWORK;
    case THREAD_REJOIN_JOIN_DISCOVERING:
    default:
      return THREAD_REJOIN_LINK_JOINING;
  }
}

/* The coprocessor as a look sees it. */
typedef struct {
  bool admitted;               // a commissioner admitted the node: OpenThread keeps that network
  bool typed;                  // the host started Thread with a dataset of its own
  thread_rejoin_link_t link;
  bool heard;                  // a datagram from the gateway since the last look
  bool listening;              // the host has the advertisement port open
} thread_rejoin_view_t;

/* What a start found an ask had left (rejoin_net_boot). */
typedef enum {
  THREAD_REJOIN_LEFT_NONE,     // nothing: no copy, or none readable beside a usable dataset
  THREAD_REJOIN_LEFT_OLD,      // the old network is OpenThread's dataset again
  THREAD_REJOIN_LEFT_NEW,      // a commissioner's network, not yet confirmed, the copy kept
  THREAD_REJOIN_LEFT_FAILED,   // no usable network: neither the dataset nor the copy
} thread_rejoin_left_t;

/* At a start of the coprocessor: the policy's state, from what the last run
 * left. Returns whether the node is still an admitted one; false, it joins as
 * a node with no network (the caller forgets the admission). */
static inline bool thread_rejoin_on_boot(thread_rejoin_t *r, uint64_t now, bool admitted, thread_rejoin_left_t left)
{
  thread_rejoin_init(r, now);
  if (!admitted) {
    return false;
  }
  if (left == THREAD_REJOIN_LEFT_NEW) {
    thread_rejoin_init_confirming(r, now);   // the host's ot_start keeps it (thread_rejoin_on_start)
  }
  return left != THREAD_REJOIN_LEFT_FAILED;
}

/* The periodic look. Never while Thread is stopped (an admission being
 * confirmed then waits for the next start as it is), never while the node
 * joins as one with no network, and never for a typed network. A host that is
 * not listening holds the clock on the old network, and confirms nothing. */
static inline thread_rejoin_action_t thread_rejoin_on_look(thread_rejoin_t *r, const thread_rejoin_view_t *v,
                                                           uint64_t now, uint32_t rnd)
{
  if (!v->admitted || v->typed ||
      !thread_rejoin_looks(r, v->link != THREAD_REJOIN_LINK_STOPPED, v->link == THREAD_REJOIN_LINK_ON_NETWORK)) {
    return THREAD_REJOIN_NONE;
  }
  if (v->heard || (!v->listening && r->phase == THREAD_REJOIN_IDLE)) {
    thread_rejoin_action_t a = thread_rejoin_heard(r, now);
    if (a != THREAD_REJOIN_NONE) {
      return a;   // DROP_OLD: on the new network; the tick after would find nothing to do
    }
  }
  return thread_rejoin_tick(r, now, rnd);
}

/* The host's ot_start: RESTORE puts the old network back with Thread off
 * before the start goes on. */
static inline thread_rejoin_action_t thread_rejoin_on_start(thread_rejoin_t *r, uint64_t now, bool typed)
{
  return thread_rejoin_starting(r, now, typed);
}

/* The host's ot_stop: RESTORE puts the old network back with Thread off. */
static inline thread_rejoin_action_t thread_rejoin_on_stop(thread_rejoin_t *r)
{
  return thread_rejoin_stopping(r);
}

/* A joiner attempt's end. @p asking: the attempt was an ask (else the node
 * joins as one with no network, and nothing here changes); @p admitted: a
 * commissioner admitted it and Thread started on the new network. */
static inline thread_rejoin_action_t thread_rejoin_on_joiner_end(thread_rejoin_t *r, uint64_t now, bool asking,
                                                                 bool admitted)
{
  if (!asking) {
    return THREAD_REJOIN_NONE;
  }
  return thread_rejoin_result(r, now, admitted);
}

#endif /* THREAD_REJOIN_LINK_H */
