// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// identify: node.do_id starts and stops the identify pattern, and
// node.rebootTmo, once taken, reads 0 and resets the node when its
// countdown runs out (identify.h).

#include <assert.h>
#include <stdio.h>

#include "identify.h"

#define TICK_MS 1000U

static void test_identify_on_and_off(void)
{
  identify_state_t s = { 0 };
  uint16_t tmo = 0;
  identify_actions_t a = identify_tick(&s, true, &tmo, TICK_MS);
  assert(a.start_identify && !a.stop_identify && s.identifying);
  a = identify_tick(&s, true, &tmo, TICK_MS);   // still on: nothing new to do
  assert(!a.start_identify && !a.stop_identify);
  a = identify_tick(&s, false, &tmo, TICK_MS);
  assert(a.stop_identify && !a.start_identify && !s.identifying);
  a = identify_tick(&s, false, &tmo, TICK_MS);
  assert(!a.start_identify && !a.stop_identify);
}

static void test_reboot_after_its_countdown(void)
{
  identify_state_t s = { 0 };
  uint16_t tmo = 5;
  identify_actions_t a = identify_tick(&s, false, &tmo, TICK_MS);
  assert(a.reboot_scheduled && !a.reboot_now);
  assert(tmo == 0);   // consumed: the gateway reads 0
  for (int i = 1; i < 5; i++) {
    a = identify_tick(&s, false, &tmo, TICK_MS);
    assert(!a.reboot_now && !a.reboot_scheduled);
  }
  a = identify_tick(&s, false, &tmo, TICK_MS);   // 5 s after it was taken
  assert(a.reboot_now && tmo == 0 && s.reboot_countdown_ms == 0);
}

static void test_a_started_countdown_cannot_be_moved(void)
{
  identify_state_t s = { 0 };
  uint16_t tmo = 3;
  (void)identify_tick(&s, false, &tmo, TICK_MS);
  tmo = 60;   // the gateway writes again mid-countdown
  identify_actions_t a = identify_tick(&s, false, &tmo, TICK_MS);
  assert(!a.reboot_scheduled && tmo == 60);
  a = identify_tick(&s, false, &tmo, TICK_MS);
  assert(!a.reboot_now);
  a = identify_tick(&s, false, &tmo, TICK_MS);
  assert(a.reboot_now);   // the first countdown's 3 s, not the new 60
}

static void test_zero_does_nothing(void)
{
  identify_state_t s = { 0 };
  uint16_t tmo = 0;
  for (int i = 0; i < 10; i++) {
    identify_actions_t a = identify_tick(&s, false, &tmo, TICK_MS);
    assert(!a.reboot_now && !a.reboot_scheduled && !a.start_identify && !a.stop_identify);
  }
}

static void test_both_at_once(void)
{
  identify_state_t s = { 0 };
  uint16_t tmo = 1;
  identify_actions_t a = identify_tick(&s, true, &tmo, TICK_MS);
  assert(a.start_identify && a.reboot_scheduled);
  a = identify_tick(&s, true, &tmo, TICK_MS);
  assert(a.reboot_now && !a.start_identify);
}

int main(void)
{
  test_identify_on_and_off();
  test_reboot_after_its_countdown();
  test_a_started_countdown_cannot_be_moved();
  test_zero_does_nothing();
  test_both_at_once();
  printf("test_identify: ok\n");
  return 0;
}
