// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// tx_power: a stored transmit power held to the node's bounds, and the
// coprocessor sent its setting at each link session's start and at each
// change, never twice the same in a session, its answer kept for `coproc`;
// and the transmit power fallback: which boots run at the defaults, and when
// a radio falls back (node/tx_power.h).

#include <assert.h>
#include <stdio.h>

#include "tx_power.h"

static void test_each_radio_tops_out_at_its_default(void)
{
  // The setting turns a radio down: its ceiling is the power it runs with
  // none written, never more, so a part that delivers more is not run above
  // what the device is certified at.
  assert(NODE_TX_POWER_MAIN_MOST == 20 && NODE_TX_POWER_MAIN_MOST == NODE_TX_POWER_MAIN_DEFAULT);
  assert(NODE_TX_POWER_COPROC_MOST == 10 && NODE_TX_POWER_COPROC_MOST == NODE_TX_POWER_COPROC_DEFAULT);
  assert(tx_power_dbm(20, NODE_TX_POWER_COPROC_MOST) == 10);   // Thread: 20 runs at 10
  assert(tx_power_dbm(11, NODE_TX_POWER_COPROC_MOST) == 10);
  assert(tx_power_dbm(20, NODE_TX_POWER_MAIN_MOST) == 20);     // Wi-SUN: 20 is its default
  assert(tx_power_dbm(21, NODE_TX_POWER_MAIN_MOST) == 20);
}

static void test_held_to_the_bounds(void)
{
  const int8_t most = NODE_TX_POWER_COPROC_MOST;
  assert(tx_power_dbm(0, most) == 0);
  assert(tx_power_dbm(-6, most) == -6);
  assert(tx_power_dbm(NODE_TX_POWER_LEAST, most) == NODE_TX_POWER_LEAST);
  assert(tx_power_dbm(most, most) == most);
  assert(tx_power_dbm(NODE_TX_POWER_LEAST - 1, most) == NODE_TX_POWER_LEAST);
  assert(tx_power_dbm(most + 1, most) == most);
  // A value no int8_t holds, as a bad `dm` write could store.
  assert(tx_power_dbm(1000, most) == most);
  assert(tx_power_dbm(-1000, most) == NODE_TX_POWER_LEAST);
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
  // Out of bounds, the coprocessor's bound is what goes, and only once.
  assert(tx_power_due(&r, 50, &dbm) && dbm == NODE_TX_POWER_COPROC_MOST);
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

static void test_the_answer_is_the_last_sends(void)
{
  tx_power_replay_t r = { 0 };
  int8_t dbm;
  tx_power_session(&r);
  assert(tx_power_due(&r, -6, &dbm));
  tx_power_sent(&r, dbm);
  assert(r.answer == TX_POWER_NO_REPLY);
  tx_power_answered(&r, -6, false);
  assert(r.answer == TX_POWER_REFUSED);   // `coproc` says refused, not sent
  assert(tx_power_due(&r, 0, &dbm));
  tx_power_sent(&r, dbm);
  assert(r.answer == TX_POWER_NO_REPLY);
  tx_power_answered(&r, -6, true);        // a late reply to the power before
  assert(r.answer == TX_POWER_NO_REPLY);
  tx_power_answered(&r, 0, true);
  assert(r.answer == TX_POWER_APPLIED);
  tx_power_session(&r);
  assert(r.answer == TX_POWER_NO_REPLY);
}

static void test_a_fallback_boot(void)
{
  // reset_cause_str()'s form: a software reset's reason in parentheses.
  assert(tx_power_fallback_boot("SYSREQ (rejoin escalation: 10900 s without gateway contact, join state 4, attempt 8)"));
  assert(tx_power_fallback_boot("SYSREQ (transmit power fallback: 1900 s without gateway contact at -20 dBm)"));
  assert(!tx_power_fallback_boot("SYSREQ (rebootTmo from gateway)"));
  assert(!tx_power_fallback_boot("POR|PIN"));
  assert(!tx_power_fallback_boot("WDOG0"));
  assert(!tx_power_fallback_boot("none"));
  // Only a reason, never other words that happen to contain one.
  assert(!tx_power_fallback_boot("SYSREQ (console: after a rejoin escalation)"));
}

static void test_a_fallback_boot_lowers_nothing(void)
{
  const char *escalation = "SYSREQ (rejoin escalation: 10900 s without gateway contact, join state 4, attempt 8)";
  assert(tx_power_boot_falls_back(escalation, -20, 10));   // turned down: the default this boot
  assert(tx_power_boot_falls_back(escalation, 9, 10));
  assert(!tx_power_boot_falls_back(escalation, 10, 10));   // at the default: nothing to fall back to
  assert(!tx_power_boot_falls_back(escalation, 15, 10));   // turned up: keeps its power
  assert(!tx_power_boot_falls_back("SYSREQ (rebootTmo from gateway)", -20, 10));   // an ordinary restart
}

static void test_a_new_setting_ends_a_fallback(void)
{
  assert(tx_power_fallback_holds(-20, -20));    // the setting it fell back from: still in force
  assert(!tx_power_fallback_holds(-20, -6));    // someone chose another power
  assert(!tx_power_fallback_holds(-20, 10));    // or the default itself
  assert(tx_power_fallback_holds(-6, -6));      // the same value again: nothing the node can see
}

static void test_a_send_not_answered_is_sent_again(void)
{
  tx_power_replay_t r = { 0 };
  int8_t dbm;
  tx_power_session(&r);
  assert(tx_power_due(&r, -20, &dbm));
  tx_power_sent(&r, -20);
  assert(!tx_power_due(&r, -20, &dbm));
  tx_power_lost(&r, -20);                 // the link timed out
  assert(tx_power_due(&r, -20, &dbm) && dbm == -20);
  tx_power_sent(&r, -20);
  tx_power_sent(&r, 10);                  // a later power went out
  tx_power_lost(&r, -20);                 // the earlier one's timeout says nothing of it
  assert(!tx_power_due(&r, 10, &dbm));
  tx_power_answered(&r, 10, true);
  assert(r.answer == TX_POWER_APPLIED);
}

static void test_the_radio_says_what_it_runs(void)
{
  tx_power_replay_t r = { 0 };
  tx_power_session(&r);
  tx_power_sent(&r, 20);
  tx_power_radio(&r, 20, 10);             // before the answer: nothing to attach it to
  assert(!r.radio_known);
  tx_power_answered(&r, 20, true);
  tx_power_radio(&r, 20, 10);             // a 10 dBm part runs 10 when sent 20
  assert(r.radio_known && r.radio_dbm == 10 && r.dbm == 20);
  tx_power_sent(&r, 5);                   // a new send forgets the last reading
  assert(!r.radio_known);
  tx_power_answered(&r, 5, true);
  tx_power_radio(&r, 20, 10);             // a late reading for the power before
  assert(!r.radio_known);
  tx_power_answered(&r, 5, false);
  tx_power_radio(&r, 5, 5);               // a refusal carries no reading
  assert(!r.radio_known);
  tx_power_session(&r);
  assert(!r.radio_known);
}

static void test_the_fallback_is_due(void)
{
  const uint32_t after = TX_POWER_FALLBACK_AFTER_S;
  const int8_t main_default = NODE_TX_POWER_MAIN_DEFAULT;
  const int8_t coproc_default = NODE_TX_POWER_COPROC_DEFAULT;
  // Turned down, out of contact, link down: due once the time is up.
  assert(!tx_power_fallback_due(-20, main_default, false, after - 1, after));
  assert(tx_power_fallback_due(-20, main_default, false, after, after));
  assert(tx_power_fallback_due(NODE_TX_POWER_LEAST, coproc_default, false, after * 4, after));
  // At the default there is nothing to fall back to.
  assert(!tx_power_fallback_due(main_default, main_default, false, after * 4, after));
  assert(!tx_power_fallback_due(coproc_default, coproc_default, false, after * 4, after));
  // Above the default (a radio whose ceiling were higher) never falls back,
  // so a far node that needs the range is not cut off.
  assert(!tx_power_fallback_due(coproc_default + 1, coproc_default, false, after * 4, after));
  assert(tx_power_fallback_due(coproc_default - 1, coproc_default, false, after, after));
  // On Wi-SUN a link that is up reaches the border router's mesh: a silent gateway is not
  // the power's doing. (Thread passes the link as down: it decides on contact alone.)
  assert(!tx_power_fallback_due(-20, main_default, true, after * 4, after));
}

int main(void)
{
  test_each_radio_tops_out_at_its_default();
  test_held_to_the_bounds();
  test_the_radio_says_what_it_runs();
  test_sent_once_a_session();
  test_a_change_is_sent();
  test_a_send_that_did_not_go_is_tried_again();
  test_a_new_session_sends_again();
  test_the_answer_is_the_last_sends();
  test_a_fallback_boot();
  test_a_fallback_boot_lowers_nothing();
  test_a_send_not_answered_is_sent_again();
  test_a_new_setting_ends_a_fallback();
  test_the_fallback_is_due();
  printf("test_tx_power: all passed\n");
  return 0;
}
