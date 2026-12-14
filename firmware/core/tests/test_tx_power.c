// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// tx_power: a stored transmit power held to the node's bounds, and the
// coprocessor sent its setting at each link session's start and at each
// change, never twice the same in a session (node/tx_power.h).

#include <assert.h>
#include <stdio.h>

#include "tx_power.h"

static void test_held_to_the_bounds(void)
{
  assert(tx_power_dbm(0) == 0);
  assert(tx_power_dbm(-6) == -6);
  assert(tx_power_dbm(NODE_TX_POWER_LEAST) == NODE_TX_POWER_LEAST);
  assert(tx_power_dbm(NODE_TX_POWER_MOST) == NODE_TX_POWER_MOST);
  assert(tx_power_dbm(NODE_TX_POWER_LEAST - 1) == NODE_TX_POWER_LEAST);
  assert(tx_power_dbm(NODE_TX_POWER_MOST + 1) == NODE_TX_POWER_MOST);
  // A value no int8_t holds, as a bad `dm` write could store.
  assert(tx_power_dbm(1000) == NODE_TX_POWER_MOST);
  assert(tx_power_dbm(-1000) == NODE_TX_POWER_LEAST);
}

static void test_sent_once_a_session(void)
{
  tx_power_replay_t r = { 0 };
  int8_t dbm = 99;
  tx_power_session(&r);
  assert(tx_power_due(&r, 10, &dbm) && dbm == 10);   // a new session: even the default goes
  tx_power_sent(&r, dbm);
  assert(!tx_power_due(&r, 10, &dbm));               // the same setting: nothing more
  assert(!tx_power_due(&r, 10, &dbm));
}

static void test_a_change_is_sent(void)
{
  tx_power_replay_t r = { 0 };
  int8_t dbm;
  tx_power_session(&r);
  assert(tx_power_due(&r, 10, &dbm));
  tx_power_sent(&r, dbm);
  assert(tx_power_due(&r, -3, &dbm) && dbm == -3);
  tx_power_sent(&r, dbm);
  assert(!tx_power_due(&r, -3, &dbm));
  // Out of bounds, the bound is what goes, and only once.
  assert(tx_power_due(&r, 50, &dbm) && dbm == NODE_TX_POWER_MOST);
  tx_power_sent(&r, dbm);
  assert(!tx_power_due(&r, 51, &dbm));
}

static void test_a_send_that_did_not_go_is_tried_again(void)
{
  tx_power_replay_t r = { 0 };
  int8_t dbm;
  tx_power_session(&r);
  assert(tx_power_due(&r, 4, &dbm));   // the link was busy: no tx_power_sent()
  assert(tx_power_due(&r, 4, &dbm) && dbm == 4);
}

static void test_a_new_session_sends_again(void)
{
  tx_power_replay_t r = { 0 };
  int8_t dbm;
  tx_power_session(&r);
  assert(tx_power_due(&r, -9, &dbm));
  tx_power_sent(&r, dbm);
  tx_power_session(&r);   // the coprocessor reset: it is back on its own default
  assert(tx_power_due(&r, -9, &dbm) && dbm == -9);
}

int main(void)
{
  test_held_to_the_bounds();
  test_sent_once_a_session();
  test_a_change_is_sent();
  test_a_send_that_did_not_go_is_tried_again();
  test_a_new_session_sends_again();
  printf("test_tx_power: all passed\n");
  return 0;
}
