// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// When an admitted Thread node asks to be admitted again (core/thread_rejoin.h).
//
// One node: a gateway outage shorter than the limit asks nothing; the first
// ask comes 20 to 25 minutes after the last datagram from the gateway, then one
// every 4 to 6 minutes for two hours, then one every 25 to 35; the gateway
// heard again stops the asking at once; a new network keeps the old copy until
// the gateway is heard there, else the old network goes back; the host's start
// after a reset keeps an admission being confirmed, and ends an ask.
//
// The coprocessor (core/thread_rejoin_link.h, as svc_net.c drives it): the
// host's start and stop and a reset of the chip, each while settled, asking
// and confirming, in every order, with what the node stores kept across a
// reset. A start after a reset keeps an admission being confirmed; no look
// while stopped turns Thread on; a start keeping one restarts the gateway
// clock, so the old network's return is not followed by an ask at once.
//
// A site: several nodes, a second at a time, in a chain from the gateway (each
// hears it only through the nodes before it, which an ask takes off the mesh
// for a while) or all in its range. A 75-minute outage and a 9-hour one end
// with every node back on the old network, none off it for longer than one ask
// after the gateway returns; and a new gateway's add window, opened in the
// first two hours or after, admits every node in its range.

#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "thread_rejoin.h"
#include "thread_rejoin_link.h"

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

#define SEC  1000U
#define MIN  (60U * SEC)
#define T0   1000U   // the clock at the start: never 0

// xorshift32, as the radio's non-cryptographic random stands in for: seeded per run.
static uint32_t s_rnd = 12345;
static uint32_t rnd(void)
{
  s_rnd ^= s_rnd << 13;
  s_rnd ^= s_rnd >> 17;
  s_rnd ^= s_rnd << 5;
  return s_rnd;
}

// ------------------------------------------------------------------ one node

typedef struct {
  thread_rejoin_t r;
  uint64_t now;
  bool copy;      // the old network's copy held
  bool on_new;    // the new network's dataset held
  int asks;
  uint64_t ask_at[64];
} node_t;

static void start(node_t *n)
{
  memset(n, 0, sizeof *n);
  n->now = T0;
  thread_rejoin_init(&n->r, n->now);
}

static void apply(node_t *n, thread_rejoin_action_t a)
{
  switch (a) {
    case THREAD_REJOIN_NONE:
      break;
    case THREAD_REJOIN_ASK:
      CHECK(!n->copy && !n->on_new);   // asks only from the old network
      n->copy = true;
      if (n->asks < 64) {
        n->ask_at[n->asks] = n->now;
      }
      n->asks++;
      break;
    case THREAD_REJOIN_RESTORE:
      CHECK(n->copy);   // nothing to put back without it
      n->copy = false;
      n->on_new = false;
      break;
    case THREAD_REJOIN_DROP_OLD:
      CHECK(n->copy && n->on_new);   // the copy goes only on the new network
      n->copy = false;
      break;
  }
  CHECK(n->copy == thread_rejoin_holds_old(&n->r));
}

static void look(node_t *n)
{
  n->now += 5U * SEC;
  apply(n, thread_rejoin_tick(&n->r, n->now, rnd()));
}

// Look every 5 s for @p ms, as link_check does; an ask ends with no one admitting.
static void run(node_t *n, uint64_t ms)
{
  for (uint64_t end = n->now + ms; n->now < end;) {
    look(n);
    if (n->r.phase == THREAD_REJOIN_ASKING) {
      n->now += 5U * SEC;   // the attempt
      apply(n, thread_rejoin_result(&n->r, n->now, false));
    }
  }
}

static void until_asking(node_t *n)
{
  while (n->r.phase != THREAD_REJOIN_ASKING) {
    look(n);
  }
}

static void heard(node_t *n)
{
  apply(n, thread_rejoin_heard(&n->r, n->now));
}

static void test_short_outage(void)
{
  node_t n;
  start(&n);
  for (int i = 0; i < 50; i++) {   // reboots and updates: 19 minutes of silence, then an advertisement
    run(&n, 19U * MIN);
    heard(&n);
  }
  CHECK(n.asks == 0);
}

static void test_schedule(void)
{
  for (int trial = 0; trial < 200; trial++) {
    node_t n;
    start(&n);
    run(&n, 10U * 60U * MIN);   // 10 hours with no gateway
    CHECK(n.asks <= 64);
    uint64_t first = n.ask_at[0] - T0;
    CHECK(first >= THREAD_REJOIN_AFTER_MS && first <= THREAD_REJOIN_AFTER_MS + THREAD_REJOIN_FIRST_SPREAD_MS);
    for (int i = 1; i < n.asks; i++) {
      uint64_t gap = n.ask_at[i] - n.ask_at[i - 1];
      uint64_t into = n.ask_at[i - 1] - n.ask_at[0];
      if (into < THREAD_REJOIN_BURST_MS) {
        CHECK(gap >= 4U * MIN && gap <= 6U * MIN + 10U * SEC);
      } else {
        CHECK(gap >= 25U * MIN && gap <= 35U * MIN + 10U * SEC);
      }
    }
    // 2 hours at one ask in 4 to 6 minutes, then the rest of the 9h35 at one in 25 to 35.
    CHECK(n.asks >= 20 + 13 && n.asks <= 31 + 20);
  }
}

static void test_heard_stops_at_once(void)
{
  node_t n;
  start(&n);
  run(&n, 40U * MIN);
  int asks = n.asks;
  CHECK(asks >= 3);
  heard(&n);
  run(&n, 19U * MIN);
  CHECK(n.asks == asks);    // and the clock starts over, first ask 20 to 25 minutes on
  run(&n, 6U * MIN);
  CHECK(n.asks >= asks + 1);
}

static void test_heard_during_an_ask(void)
{
  node_t n;
  start(&n);
  until_asking(&n);
  heard(&n);   // a datagram queued before the ask, read after it began
  n.now += 5U * SEC;
  apply(&n, thread_rejoin_result(&n.r, n.now, false));
  CHECK(!n.copy);
  int asks = n.asks;
  run(&n, 19U * MIN);
  CHECK(n.asks == asks);
}

static void test_new_network_confirmed(void)
{
  node_t n;
  start(&n);
  until_asking(&n);
  apply(&n, thread_rejoin_result(&n.r, n.now, true));
  n.on_new = true;
  CHECK(n.copy && n.r.phase == THREAD_REJOIN_CONFIRMING);
  for (int i = 0; i < 12; i++) {   // attaching: a minute without the gateway keeps the copy
    look(&n);
  }
  CHECK(n.copy);
  heard(&n);
  CHECK(!n.copy && n.on_new && n.r.phase == THREAD_REJOIN_IDLE);
  int asks = n.asks;
  run(&n, 19U * MIN);
  CHECK(n.asks == asks);
}

static void test_new_network_never_confirmed(void)
{
  node_t n;
  start(&n);
  until_asking(&n);
  uint64_t asked = n.now;
  apply(&n, thread_rejoin_result(&n.r, n.now, true));
  n.on_new = true;
  while (n.copy) {
    look(&n);
  }
  CHECK(!n.on_new);   // back on the old network
  CHECK(n.now - asked >= THREAD_REJOIN_CONFIRM_MS && n.now - asked <= THREAD_REJOIN_CONFIRM_MS + 5U * SEC);
  int asks = n.asks;
  run(&n, 7U * MIN);
  CHECK(n.asks == asks + 1);   // and asks again on schedule
}

static void test_reset_while_confirming(void)
{
  node_t n;
  start(&n);
  thread_rejoin_init_confirming(&n.r, n.now);
  n.copy = true;
  n.on_new = true;
  heard(&n);
  CHECK(!n.copy);

  start(&n);
  thread_rejoin_init_confirming(&n.r, n.now);
  n.copy = true;
  n.on_new = true;
  run(&n, THREAD_REJOIN_CONFIRM_MS + 5U * SEC);
  CHECK(!n.copy && !n.on_new);
  CHECK(n.asks == 0);   // the clock runs from the start
  run(&n, 20U * MIN);
  CHECK(n.asks >= 1);
}

// The host's ot_start after a reset of either chip (it sends one at every new
// link session), and ot_stop.
static void test_start_and_stop(void)
{
  node_t n;
  // A reset while confirming, then the host's ot_start: the new network stays.
  start(&n);
  thread_rejoin_init_confirming(&n.r, n.now);
  n.copy = true;
  n.on_new = true;
  n.now += 30U * SEC;
  apply(&n, thread_rejoin_starting(&n.r, n.now, false));
  CHECK(n.copy && n.on_new && n.r.phase == THREAD_REJOIN_CONFIRMING);
  CHECK(n.r.confirm_by_ms == n.now + THREAD_REJOIN_CONFIRM_MS);   // a fresh 5 minutes from the start
  heard(&n);
  CHECK(!n.copy && n.on_new);

  // A stop while confirming keeps it too, with no look while stopped (an hour
  // here, as svc_net.c's link_check runs it); the start after goes on.
  start(&n);
  until_asking(&n);
  apply(&n, thread_rejoin_result(&n.r, n.now, true));
  n.on_new = true;
  apply(&n, thread_rejoin_stopping(&n.r));
  CHECK(n.copy && n.r.phase == THREAD_REJOIN_CONFIRMING);
  for (int i = 0; i < 720; i++) {
    n.now += 5U * SEC;
    if (thread_rejoin_looks(&n.r, false, false)) {
      apply(&n, thread_rejoin_tick(&n.r, n.now, rnd()));
    }
  }
  CHECK(n.copy && n.on_new && n.r.phase == THREAD_REJOIN_CONFIRMING);
  apply(&n, thread_rejoin_starting(&n.r, n.now, false));
  CHECK(n.copy && n.r.phase == THREAD_REJOIN_CONFIRMING);
  CHECK(n.r.confirm_by_ms == n.now + THREAD_REJOIN_CONFIRM_MS);
  CHECK(thread_rejoin_looks(&n.r, true, false));   // started on the new network: looks again
  // A start with a typed dataset replaces it: the old copy goes back first.
  apply(&n, thread_rejoin_starting(&n.r, n.now, true));
  CHECK(!n.copy && !n.on_new && n.r.phase == THREAD_REJOIN_IDLE);

  // A stop or a start while an ask runs: the old network back.
  start(&n);
  until_asking(&n);
  apply(&n, thread_rejoin_stopping(&n.r));
  CHECK(!n.copy && n.r.phase == THREAD_REJOIN_IDLE);
  apply(&n, thread_rejoin_result(&n.r, n.now, false));   // the attempt's late end: nothing
  start(&n);
  until_asking(&n);
  int asks = n.asks;
  apply(&n, thread_rejoin_starting(&n.r, n.now, false));
  CHECK(!n.copy && n.r.phase == THREAD_REJOIN_IDLE);
  run(&n, 19U * MIN);   // and the clock from the start
  CHECK(n.asks == asks);

  // A node joining as one with no network (started, not on an admitted
  // network, no copy) never looks, so never asks.
  start(&n);
  CHECK(!thread_rejoin_looks(&n.r, true, false));
  CHECK(thread_rejoin_looks(&n.r, true, true) && !thread_rejoin_looks(&n.r, false, true));

  // A start on the old network: nothing, the clock from the start.
  start(&n);
  run(&n, 19U * MIN);
  apply(&n, thread_rejoin_starting(&n.r, n.now, false));
  run(&n, 19U * MIN);
  CHECK(n.asks == 0);
}

static void test_stale_and_cancelled(void)
{
  node_t n;
  start(&n);
  apply(&n, thread_rejoin_result(&n.r, n.now, true));    // no ask running: nothing
  apply(&n, thread_rejoin_result(&n.r, n.now, false));
  CHECK(n.r.phase == THREAD_REJOIN_IDLE);
  until_asking(&n);
  thread_rejoin_cancel(&n.r);   // the copy not kept
  n.copy = false;
  CHECK(n.r.phase == THREAD_REJOIN_IDLE);
  uint64_t at = n.now;
  int asks = n.asks;
  until_asking(&n);
  CHECK(n.asks == asks + 1);
  CHECK(n.now - at >= 4U * MIN);   // the next ask on schedule, not at once
}

// --------------------------------------------------------- the coprocessor

typedef struct {
  thread_rejoin_t r;
  uint64_t now;
  thread_rejoin_join_t join;   // svc_net.c's join state
  bool rejoining;              // the joiner attempt is an ask
  bool typed;
  // What NVM3 keeps across a reset.
  bool admitted;
  bool copy;      // the old network's copy (rejoin_net)
  bool on_new;    // OpenThread's dataset is a commissioner's new network
  uint64_t attempt_end;   // an ask's joiner attempt running until (0: none)
  int asks;
  uint64_t last_ask;
  uint64_t restored_at;   // the last RESTORE
  int confirmed;
} copro_t;

// The link as svc_net.c gives it to the decisions.
static thread_rejoin_link_t copro_link(const copro_t *c)
{
  return thread_rejoin_link_of(c->join, c->rejoining);
}

static void copro_act(copro_t *c, thread_rejoin_action_t a)
{
  switch (a) {
    case THREAD_REJOIN_NONE:
      break;
    case THREAD_REJOIN_ASK:
      CHECK(c->admitted && !c->typed && copro_link(c) == THREAD_REJOIN_LINK_ON_NETWORK);
      CHECK(!c->copy && !c->on_new);
      c->copy = true;
      c->join = THREAD_REJOIN_JOIN_COMMISSIONING;
      c->rejoining = true;
      c->attempt_end = c->now + 10U * SEC;
      c->asks++;
      c->last_ask = c->now;
      break;
    case THREAD_REJOIN_RESTORE:
      CHECK(c->copy);
      c->copy = false;
      c->on_new = false;
      c->attempt_end = 0;
      c->restored_at = c->now;
      c->rejoining = false;
      if (c->join != THREAD_REJOIN_JOIN_IDLE) {
        c->join = THREAD_REJOIN_JOIN_ATTACHING;   // old_net_rejoin: Thread back on the old network
      }
      break;
    case THREAD_REJOIN_DROP_OLD:
      CHECK(c->copy && c->on_new && copro_link(c) == THREAD_REJOIN_LINK_ON_NETWORK);
      c->copy = false;
      c->on_new = false;   // confirmed: the node's network from now on
      c->confirmed++;
      break;
  }
  CHECK(c->copy == thread_rejoin_holds_old(&c->r));
}

// A reset of the chip: what NVM3 holds, as rejoin_net_boot leaves it, then the
// policy from it (svc_net_init). Thread stays off until the host starts it.
static void copro_boot(copro_t *c)
{
  c->join = THREAD_REJOIN_JOIN_IDLE;
  c->rejoining = false;
  c->typed = false;
  c->attempt_end = 0;
  thread_rejoin_left_t left = THREAD_REJOIN_LEFT_NONE;
  if (c->admitted && c->copy) {
    if (c->on_new) {
      left = THREAD_REJOIN_LEFT_NEW;
    } else {
      left = THREAD_REJOIN_LEFT_OLD;   // the old network put back, the copy dropped
      c->copy = false;
    }
  }
  if (!thread_rejoin_on_boot(&c->r, c->now, c->admitted, left)) {
    c->admitted = false;
  }
  CHECK(c->copy == thread_rejoin_holds_old(&c->r));
}

static void copro_new(copro_t *c, bool admitted)
{
  memset(c, 0, sizeof *c);
  c->now = T0;
  c->admitted = admitted;
  copro_boot(c);
}

// The host's ot_start (with a dataset of its own when @p typed).
static void copro_start(copro_t *c, bool typed)
{
  copro_act(c, thread_rejoin_on_start(&c->r, c->now, typed));
  c->attempt_end = 0;
  c->typed = typed;
  if (typed) {
    c->admitted = false;   // a typed network replaces the admitted one
    c->on_new = false;
  }
  c->rejoining = false;
  c->join = c->admitted || typed ? THREAD_REJOIN_JOIN_ATTACHING : THREAD_REJOIN_JOIN_COMMISSIONING;
}

static void copro_stop(copro_t *c)
{
  copro_act(c, thread_rejoin_on_stop(&c->r));
  c->attempt_end = 0;
  c->join = THREAD_REJOIN_JOIN_IDLE;
  c->rejoining = false;
}

// One link_check look, 5 s on; an ask's attempt ends unanswered unless
// @p admit. @p heard: a gateway datagram since the last look.
static void copro_look(copro_t *c, bool heard, bool listening, bool admit)
{
  c->now += 5U * SEC;
  if (c->attempt_end != 0 && c->now >= c->attempt_end) {
    bool asking = copro_link(c) == THREAD_REJOIN_LINK_ASKING;
    c->attempt_end = 0;
    if (admit) {
      c->on_new = true;
      c->join = THREAD_REJOIN_JOIN_ATTACHING;
      c->rejoining = false;
    }
    copro_act(c, thread_rejoin_on_joiner_end(&c->r, c->now, asking, admit));
  }
  thread_rejoin_view_t v = { c->admitted, c->typed, copro_link(c), heard, listening };
  thread_rejoin_link_t was = copro_link(c);
  thread_rejoin_action_t a = thread_rejoin_on_look(&c->r, &v, c->now, rnd());
  if (was == THREAD_REJOIN_LINK_STOPPED) {
    CHECK(a == THREAD_REJOIN_NONE);   // nothing turns Thread on while the host has it stopped
  }
  copro_act(c, a);
}

static void copro_run(copro_t *c, uint64_t ms, bool listening)
{
  for (uint64_t end = c->now + ms; c->now < end;) {
    copro_look(c, false, listening, false);
  }
}

// The three states a node can be in when an event comes.
typedef enum { IN_SETTLED, IN_ASKING, IN_CONFIRMING } copro_state_t;

static void copro_into(copro_t *c, copro_state_t state)
{
  copro_new(c, true);
  copro_start(c, false);
  if (state == IN_SETTLED) {
    copro_run(c, 10U * MIN, true);
    return;
  }
  for (int i = 0; i < 1000 && copro_link(c) != THREAD_REJOIN_LINK_ASKING; i++) {
    copro_look(c, false, true, false);
  }
  CHECK(copro_link(c) == THREAD_REJOIN_LINK_ASKING);
  if (state == IN_CONFIRMING) {
    c->now = c->attempt_end - 5U * SEC;
    copro_look(c, false, true, true);
    CHECK(c->on_new && c->copy && c->r.phase == THREAD_REJOIN_CONFIRMING);
  }
}

// No ask for 20 minutes from @p from.
static void copro_quiet_from(copro_t *c, uint64_t from)
{
  int asks = c->asks;
  copro_run(c, from + THREAD_REJOIN_AFTER_MS - c->now - 5U * SEC, true);
  CHECK(c->asks == asks);
}

static void test_copro_start(void)
{
  copro_t c;
  // Settled: nothing, the clock from the start.
  copro_into(&c, IN_SETTLED);
  copro_start(&c, false);
  CHECK(!c.copy && copro_link(&c) == THREAD_REJOIN_LINK_ON_NETWORK);
  copro_quiet_from(&c, c.now);
  // Asking: the old network back, the clock from the start; the attempt's late end changes nothing.
  copro_into(&c, IN_ASKING);
  uint64_t at = c.now;
  copro_start(&c, false);
  CHECK(!c.copy && !c.on_new && c.r.phase == THREAD_REJOIN_IDLE);
  copro_act(&c, thread_rejoin_on_joiner_end(&c.r, c.now, false, false));
  copro_quiet_from(&c, at);
  // Confirming: the new network stays, a fresh 5 minutes to hear the gateway.
  copro_into(&c, IN_CONFIRMING);
  c.now += 2U * MIN;
  copro_start(&c, false);
  CHECK(c.copy && c.on_new && c.r.confirm_by_ms == c.now + THREAD_REJOIN_CONFIRM_MS);
  copro_look(&c, true, true, false);
  CHECK(!c.copy && c.confirmed == 1);
  // Confirming, a typed start: the old network back before the typed one.
  copro_into(&c, IN_CONFIRMING);
  copro_start(&c, true);
  CHECK(!c.copy && !c.on_new && !c.admitted);
  copro_run(&c, 10U * 60U * MIN, true);
  CHECK(c.asks == 1);   // a typed network never asks
}

static void test_copro_stop(void)
{
  copro_t c;
  // Settled: nothing, and no look while stopped.
  copro_into(&c, IN_SETTLED);
  copro_stop(&c);
  copro_run(&c, 60U * MIN, true);
  CHECK(c.asks == 0);
  copro_start(&c, false);
  copro_quiet_from(&c, c.now);
  // Asking: the old network back.
  copro_into(&c, IN_ASKING);
  copro_stop(&c);
  CHECK(!c.copy && c.r.phase == THREAD_REJOIN_IDLE);
  int asks = c.asks;
  copro_run(&c, 60U * MIN, true);
  CHECK(c.asks == asks && copro_link(&c) == THREAD_REJOIN_LINK_STOPPED);
  // Confirming: kept through an hour stopped (no look turns Thread on), then
  // the start goes on and the gateway heard confirms it.
  copro_into(&c, IN_CONFIRMING);
  copro_stop(&c);
  copro_run(&c, 60U * MIN, true);
  CHECK(c.copy && c.on_new && copro_link(&c) == THREAD_REJOIN_LINK_STOPPED);
  copro_start(&c, false);
  copro_look(&c, true, true, false);
  CHECK(!c.copy && c.confirmed == 1);
}

static void test_copro_reset(void)
{
  copro_t c;
  // Settled.
  copro_into(&c, IN_SETTLED);
  copro_boot(&c);
  copro_start(&c, false);
  CHECK(c.admitted && !c.copy);
  copro_quiet_from(&c, c.now);
  // Asking: the start finds the old network put back.
  copro_into(&c, IN_ASKING);
  uint64_t at = c.now;
  copro_boot(&c);
  CHECK(c.admitted && !c.copy && !c.on_new);
  copro_start(&c, false);
  copro_quiet_from(&c, at);
  // Confirming: the host's start after the reset keeps it, then either the
  // gateway is heard, or the old network goes back.
  copro_into(&c, IN_CONFIRMING);
  copro_boot(&c);
  CHECK(c.copy && c.on_new && c.r.phase == THREAD_REJOIN_CONFIRMING);
  c.now += 30U * SEC;
  copro_start(&c, false);
  CHECK(c.copy && c.on_new);
  copro_look(&c, true, true, false);
  CHECK(!c.copy && c.confirmed == 1 && c.admitted);
  copro_into(&c, IN_CONFIRMING);
  copro_boot(&c);
  copro_start(&c, false);
  copro_run(&c, THREAD_REJOIN_CONFIRM_MS + 5U * SEC, true);
  CHECK(!c.copy && !c.on_new && c.admitted);
}

// A reset while confirming, the host's start a minute on, a stop, and the
// start an hour later. The gateway never heard, the old network goes back 5
// minutes after that start, and the next ask is 20 minutes from that start
// (the gateway clock's), not at the next look.
static void test_copro_stale_clock(void)
{
  copro_t c;
  copro_into(&c, IN_CONFIRMING);
  copro_boot(&c);
  c.now += 1U * MIN;
  copro_start(&c, false);
  c.now += 1U * MIN;
  copro_stop(&c);
  copro_run(&c, 60U * MIN, true);
  copro_start(&c, false);
  uint64_t started = c.now;
  while (c.copy) {
    copro_look(&c, false, true, false);
  }
  CHECK(c.restored_at - started >= THREAD_REJOIN_CONFIRM_MS &&
        c.restored_at - started <= THREAD_REJOIN_CONFIRM_MS + 5U * SEC);
  copro_quiet_from(&c, started);
}

// A host not listening on the advertisement port: the clock held on the old
// network, so no ask; and a new network never confirmed, so the old one back.
static void test_copro_not_listening(void)
{
  copro_t c;
  copro_into(&c, IN_SETTLED);
  copro_run(&c, 10U * 60U * MIN, false);
  CHECK(c.asks == 0);
  copro_into(&c, IN_CONFIRMING);
  for (int i = 0; i < 70 && c.copy; i++) {
    copro_look(&c, false, false, false);
  }
  CHECK(!c.copy && !c.on_new && c.confirmed == 0);
}

// A node joining as one with no network (a joiner, or a discovery by name)
// never asks.
static void test_copro_plain_joiner(void)
{
  copro_t c;
  copro_new(&c, false);
  copro_start(&c, false);
  CHECK(copro_link(&c) == THREAD_REJOIN_LINK_JOINING);
  copro_run(&c, 10U * 60U * MIN, true);
  CHECK(c.asks == 0);
  // An admitted node whose link is joining (its attempt not an ask) neither.
  copro_new(&c, true);
  copro_start(&c, false);
  c.join = THREAD_REJOIN_JOIN_DISCOVERING;   // a discovery by name
  copro_run(&c, 10U * 60U * MIN, true);
  CHECK(c.asks == 0);
  // Nor one on a typed network, whatever else the view says.
  copro_new(&c, true);
  copro_start(&c, false);
  c.typed = true;
  copro_run(&c, 10U * 60U * MIN, true);
  CHECK(c.asks == 0);
}

// Starts, stops, resets, looks and admissions in random order: every action
// fits the state it comes in (copro_act's checks), and none while stopped.
static void test_copro_any_order(void)
{
  for (int trial = 0; trial < 2000; trial++) {
    copro_t c;
    copro_new(&c, true);
    copro_start(&c, false);
    for (int e = 0; e < 400; e++) {
      uint32_t x = rnd() % 1000;
      if (x < 4) {
        copro_boot(&c);
      } else if (x < 10) {
        copro_stop(&c);
      } else if (x < 16) {
        copro_start(&c, false);
      } else if (x < 17) {
        copro_start(&c, true);
      } else {
        bool heard = rnd() % 100 < 2;
        c.now += (uint64_t)(rnd() % 4U) * MIN;   // and gaps of up to 3 minutes
        copro_look(&c, heard, rnd() % 10 != 0, rnd() % 4 == 0);
      }
    }
  }
}

// ---------------------------------------------------------------------- a site

#define NODES     6
#define ADV_S     10U   // the gateway's advertisement interval (its default)
#define LOOK_S    5U    // link_check's period
#define ASK_S     10U   // an ask no one answers: a 16-channel discovery scan, 4.8 s, doubled
#define ATTACH_S  20U   // back on the old network: attached and routing again

typedef enum { ON_OLD, ASKING, ATTACHING, ON_NEW } where_t;

typedef struct {
  thread_rejoin_t r;
  where_t where;
  uint64_t until;              // ASKING, ATTACHING: when it ends
  unsigned off_after_return;   // seconds off the old network after the gateway returned
  int asks;
  int asks_after_return;
  bool heard_after_return;
  bool copy;
} site_node_t;

typedef struct {
  site_node_t n[NODES];
  bool star;                  // every node in the gateway's range (else a chain)
  bool gateway_up;
  bool new_gateway;           // the gateway came back with a new network
  uint64_t window_from, window_to;   // the new gateway's add window, in seconds
  uint64_t returned;          // when the gateway came back; 0: not yet
  int most_off;               // the most nodes off the old network at once
} site_t;

// Whether node @p i hears the gateway now: on its network, and in a chain, every
// node between it and the gateway on it too.
static bool reaches(const site_t *s, int i)
{
  if (!s->gateway_up) {
    return false;
  }
  where_t want = s->new_gateway ? ON_NEW : ON_OLD;
  for (int j = s->star ? i : 0; j <= i; j++) {
    if (s->n[j].where != want) {
      return false;
    }
  }
  return true;
}

// Whether a commissioner admits node @p i now: the window open, and in range
// of a device on the new network (in a chain, hop by hop).
static bool admits(const site_t *s, int i, uint64_t t)
{
  if (!s->new_gateway || !s->gateway_up || t < s->window_from || t >= s->window_to) {
    return false;
  }
  return s->star || i == 0 || s->n[i - 1].where == ON_NEW;
}

static void site_act(site_t *s, int i, thread_rejoin_action_t a, uint64_t t)
{
  site_node_t *n = &s->n[i];
  switch (a) {
    case THREAD_REJOIN_NONE:
      break;
    case THREAD_REJOIN_ASK:
      CHECK(n->where == ON_OLD && !n->copy);
      n->copy = true;
      n->where = ASKING;
      n->until = t + ASK_S;
      n->asks++;
      if (s->returned != 0) {
        n->asks_after_return++;
      }
      break;
    case THREAD_REJOIN_RESTORE:
      CHECK(n->copy);
      n->copy = false;
      n->where = ATTACHING;
      n->until = t + ATTACH_S;
      break;
    case THREAD_REJOIN_DROP_OLD:
      CHECK(n->copy && n->where == ON_NEW);
      n->copy = false;
      break;
  }
  CHECK(n->copy == thread_rejoin_holds_old(&n->r));
}

// Run the site a second at a time over [@p from, @p to).
static void site_run(site_t *s, uint64_t from, uint64_t to)
{
  for (uint64_t t = from; t < to; t++) {
    uint64_t ms = t * SEC;
    int off = 0;
    for (int i = 0; i < NODES; i++) {
      site_node_t *n = &s->n[i];
      if (n->where == ASKING && t >= n->until) {
        bool admitted = admits(s, i, t);
        if (admitted) {
          n->where = ON_NEW;
        }
        site_act(s, i, thread_rejoin_result(&n->r, ms, admitted), t);
      } else if (n->where == ATTACHING && t >= n->until) {
        n->where = ON_OLD;
      }
      if (n->where == ASKING || n->where == ATTACHING) {
        off++;
        if (s->returned != 0) {
          n->off_after_return++;
        }
      }
    }
    if (off > s->most_off) {
      s->most_off = off;
    }
    for (int i = 0; i < NODES; i++) {
      site_node_t *n = &s->n[i];
      if (t % ADV_S == 0 && reaches(s, i)) {
        site_act(s, i, thread_rejoin_heard(&n->r, ms), t);
        if (s->returned != 0) {
          n->heard_after_return = true;
        }
      }
      if (t % LOOK_S == (unsigned)i % LOOK_S) {   // each node looks at its own phase
        site_act(s, i, thread_rejoin_tick(&n->r, ms, rnd()), t);
      }
    }
  }
}

static void site_start(site_t *s, bool star)
{
  memset(s, 0, sizeof *s);
  s->star = star;
  s->gateway_up = true;
  for (int i = 0; i < NODES; i++) {
    thread_rejoin_init(&s->n[i].r, T0);
  }
}

static int s_most_off;   // over every outage the site runs: the most nodes off at once

// The old gateway away for @p outage_min minutes, then back.
static void test_site_outage(unsigned outage_min, bool star, uint32_t seed)
{
  site_t s;
  s_rnd = seed;
  site_start(&s, star);
  uint64_t down = 600;
  uint64_t up = down + outage_min * 60U;
  site_run(&s, 1, down);
  s.gateway_up = false;
  site_run(&s, down, up);
  s.gateway_up = true;
  s.returned = up;
  site_run(&s, up, up + 30U * 60U);
  for (int i = 0; i < NODES; i++) {
    site_node_t *n = &s.n[i];
    CHECK(n->where == ON_OLD && !n->copy);
    CHECK(n->heard_after_return);
    CHECK(n->asks_after_return <= 1);
    CHECK(n->off_after_return <= ASK_S + ATTACH_S);   // one ask at most
    if (outage_min < 20) {
      CHECK(n->asks == 0);
    } else if (outage_min >= 26) {
      CHECK(n->asks >= 1);
    }
  }
  if (s.most_off > s_most_off) {
    s_most_off = s.most_off;
  }
}

// The gateway back with a new network, and a person's add window of
// @p window_min minutes opened @p open_min minutes into the outage.
static void test_site_new_network(unsigned open_min, unsigned window_min, uint32_t seed)
{
  site_t s;
  s_rnd = seed;
  site_start(&s, true);
  uint64_t down = 600;
  site_run(&s, 1, down);
  s.gateway_up = false;
  site_run(&s, down, down + 5U * 60U);
  s.gateway_up = true;   // the new gateway, a few minutes later
  s.new_gateway = true;
  s.window_from = down + open_min * 60U;
  s.window_to = s.window_from + window_min * 60U;
  site_run(&s, down + 5U * 60U, s.window_to + 10U * 60U);
  for (int i = 0; i < NODES; i++) {
    CHECK(s.n[i].where == ON_NEW && !s.n[i].copy);
  }
}

int main(void)
{
  test_short_outage();
  test_schedule();
  test_heard_stops_at_once();
  test_heard_during_an_ask();
  test_new_network_confirmed();
  test_new_network_never_confirmed();
  test_reset_while_confirming();
  test_start_and_stop();
  test_stale_and_cancelled();
  test_copro_start();
  test_copro_stop();
  test_copro_reset();
  test_copro_stale_clock();
  test_copro_not_listening();
  test_copro_plain_joiner();
  test_copro_any_order();

  for (uint32_t seed = 1; seed <= 100; seed++) {
    test_site_outage(5, false, seed);          // a reboot
    test_site_outage(19, false, seed);         // just under the limit
    test_site_outage(75, false, seed);         // the 75-minute gap, in a chain
    test_site_outage(75, true, seed);
    test_site_outage(9U * 60U, false, seed);   // hours: into the slow asks
    test_site_new_network(30, 10, seed);       // a default window in the first two hours
    test_site_new_network(180, 36, seed);      // a 36-minute one after
  }
  CHECK(s_most_off < NODES);   // the spread: a site never leaves its mesh all at once
  printf("test_thread_rejoin: %d checks passed (at most %d of %d nodes off at once)\n", s_checks, s_most_off,
         NODES);
  return 0;
}
