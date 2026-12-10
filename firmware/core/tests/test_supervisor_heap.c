// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The supervisor's feed of the heap guard's state to a trial
// (supervisor.c's watch(), bundle_mgr_trial_heap_watch()): its once-a-second
// watch driven here with a scripted VM, the bundle manager stubbed. A trial's
// pass waits while the guard counts a low heap in its window, the guard's
// verdict reaches the trial before the wait ends, and a heap that recovers
// ends the wait with no verdict. Before ready() on trial, and while a
// restart is pending, the guard does not count and the pass does not wait.
// Not on trial, the verdict is the plain restart.

#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "app.h"
#include "bundle_mgr.h"
#include "cli.h"
#include "console.h"
#include "fault.h"
#include "features.h"
#include "fs_layout.h"
#include "heap_guard.h"
#include "app_area.h"
#include "nvm3_default.h"
#include "reset.h"
#include "safe_out.h"
#include "supervisor.h"
#include "vm.h"

// ---------------------------------------------------------------- the stubs

static PeriodicEventHandler_t s_watch;
static vm_status_t s_vm;
static uint32_t s_beat;
static bool s_trial, s_window, s_busy;

// What the watch did, in order: 'W'/'w' the feed true/false, 'L' the trial's
// verdict (bundle_mgr_trial_heap_low()), 'R' a restart.
static char s_calls[64];
static size_t s_ncalls;
static void did(char c)
{
  assert(s_ncalls < sizeof s_calls - 1);
  s_calls[s_ncalls++] = c;
  s_calls[s_ncalls] = '\0';
}

app_timer_t register_periodic_event(PeriodicEventHandler_t handler, uint32_t period_ms)
{
  assert(period_ms == 1000);
  s_watch = handler;
  return (app_timer_t)1;
}
void vm_status(vm_status_t *out) { *out = s_vm; }
uint32_t vm_heartbeat(void) { return ++s_beat; }   // never still: no hang path
void vm_start(void) {}
void vm_restart(void) { did('R'); }
void vm_interrupt(void) {}
void vm_interrupt_hung(void) {}
void vm_attach_console(void) {}

bool bundle_mgr_trial(void) { return s_trial; }
bool bundle_mgr_trial_window(void) { return s_window; }
bool bundle_mgr_busy(void) { return s_busy; }
bool bundle_mgr_holding(void) { return false; }
void bundle_mgr_trial_heap_watch(bool low) { did(low ? 'W' : 'w'); }
void bundle_mgr_trial_heap_low(void) { did('L'); }
void bundle_mgr_crash_loop(bool wanted, bool looping) { (void)wanted; (void)looping; }
void bundle_mgr_init(void) {}
void bundle_mgr_show(void) {}
void bundle_mgr_cli_install(int argc, char *argv[]) { (void)argc; (void)argv; }
void bundle_mgr_cli_rollback(void) {}

void cli_register(const char *name, cli_fn_t fn, const char *help) { (void)name; (void)fn; (void)help; }
bool cli_capturing(void) { return false; }
console_owner_t console_owner(void) { return CONSOLE_CLI; }
void console_give_to_vm(bool echo) { (void)echo; }
void fault_cli(int argc, char *argv[]) { (void)argc; (void)argv; }
void fs_layout_init(void) {}
void fs_layout_show(void) {}
void fs_layout_request_format(void) {}
void app_area_init(void) {}
void app_area_show(void) {}
void safe_out_all_safe(const char *why) { (void)why; }
void reset_reboot(const char *why)
{
  fprintf(stderr, "unexpected reboot: %s\n", why);
  abort();
}

uint64_t core_uptime_ms(void) { return 1000u * s_beat; }   // the log's timestamps

static app_properties_t s_app;
app_properties_t *features_get_app(void) { return &s_app; }

static nvm3_Handle_t s_nvm3;
nvm3_Handle_t *nvm3_defaultHandle = &s_nvm3;
Ecode_t nvm3_getObjectInfo(nvm3_Handle_t *h, nvm3_ObjectKey_t key, uint32_t *type, size_t *len)
{
  (void)h; (void)key; (void)type; (void)len;
  return ECODE_NVM3_ERR_KEY_NOT_FOUND;
}
Ecode_t nvm3_readData(nvm3_Handle_t *h, nvm3_ObjectKey_t key, void *value, size_t len)
{
  (void)h; (void)key; (void)value; (void)len;
  return ECODE_NVM3_ERR_KEY_NOT_FOUND;
}
Ecode_t nvm3_writeData(nvm3_Handle_t *h, nvm3_ObjectKey_t key, const void *value, size_t len)
{
  (void)h; (void)key; (void)value; (void)len;
  return ECODE_NVM3_OK;   // the failure count
}

// ---------------------------------------------------------------- the script

#define LOW  1000u                    // under HEAP_LOW_FREE and HEAP_LOW_BLOCK
#define HIGH (2u * HEAP_LOW_FREE)

// One second: a collection that left @p after free (0: none this second),
// and the once-a-second sample's free bytes @p sample. Returns what the watch
// did that second.
static const char *tick(uint32_t after, uint32_t sample)
{
  if (after != 0) {
    s_vm.gc_collections++;
    s_vm.gc_free_after_gc = s_vm.gc_max_free_after_gc = after;
  }
  s_vm.gc_free = s_vm.gc_max_free = sample;
  s_ncalls = 0;
  s_calls[0] = '\0';
  s_watch(NULL);
  return s_calls;
}

static void settle(void)               // a healthy second: the guard counts nothing
{
  assert(strcmp(tick(HIGH, HIGH), "w") == 0);
}

// A leak in the trial's window: the pass waits every second the guard
// counts, and at the guard's limit the verdict comes first and the wait
// ends with it, in the same second. No plain restart: the trial's rollback
// is the bundle manager's.
static void a_leak_in_the_window_holds_the_pass_then_fails_it(void)
{
  s_trial = s_window = true;
  settle();
  assert(strcmp(tick(LOW, LOW), "W") == 0);   // the first low collection
  int held = 1;
  const char *c;
  while (strcmp(c = tick(0, LOW), "W") == 0) {
    held++;
    assert(held <= (int)HEAP_LOW_S + 1);
  }
  assert(strcmp(c, "Lw") == 0);                // the verdict, then the wait ends
  assert(held == (int)HEAP_LOW_S);             // HEAP_LOW_S seconds held, the verdict in the next
  settle();
  printf("test_supervisor_heap: a leak in the window holds the pass %d s, then fails the trial\n", held);
}

// The heap recovers at a collection: the wait ends with no verdict, and the
// trial may pass.
static void a_recovered_heap_releases_the_pass(void)
{
  s_trial = s_window = true;
  settle();
  assert(strcmp(tick(LOW, LOW), "W") == 0);
  for (int i = 0; i < 10; i++) {
    assert(strcmp(tick(0, LOW), "W") == 0);
  }
  assert(strcmp(tick(HIGH, HIGH), "w") == 0);  // recovered: no 'L'
  for (int i = 0; i < 2 * (int)HEAP_LOW_S; i++) {
    assert(strcmp(tick(0, HIGH), "w") == 0);
  }
  printf("test_supervisor_heap: a heap that recovers releases the pass, no verdict\n");
}

// Between collections, a sample that shows enough is enough.
static void a_sample_showing_room_releases_the_pass(void)
{
  s_trial = s_window = true;
  settle();
  assert(strcmp(tick(LOW, LOW), "W") == 0);
  assert(strcmp(tick(0, LOW), "W") == 0);
  assert(strcmp(tick(0, HIGH), "w") == 0);
  printf("test_supervisor_heap: a sample showing room between collections releases the pass\n");
}

// On trial before ready() (outside its window), and while a restart is
// pending, the guard counts nothing, so nothing holds the pass.
static void outside_the_window_and_at_a_restart_nothing_waits(void)
{
  s_trial = true;
  s_window = false;
  for (int i = 0; i < 2 * (int)HEAP_LOW_S; i++) {
    assert(strcmp(tick(LOW, LOW), "w") == 0);
  }
  s_window = true;
  s_vm.restart_pending = true;
  for (int i = 0; i < 2 * (int)HEAP_LOW_S; i++) {
    assert(strcmp(tick(LOW, LOW), "w") == 0);
  }
  s_vm.restart_pending = false;
  // An install under way (busy, not on trial) is the same.
  s_trial = false;
  s_busy = true;
  s_window = false;
  assert(strcmp(tick(LOW, LOW), "w") == 0);
  s_busy = false;
  settle();
  printf("test_supervisor_heap: before ready(), at a pending restart and in an install nothing waits\n");
}

// Not on trial: the same count, and the verdict is the plain restart.
static void not_on_trial_the_verdict_is_a_restart(void)
{
  s_trial = s_window = false;
  settle();
  assert(strcmp(tick(LOW, LOW), "W") == 0);
  const char *c;
  int held = 1;
  while (strcmp(c = tick(0, LOW), "W") == 0) {
    held++;
    assert(held <= 400);
  }
  assert(strcmp(c, "Rw") == 0);
  settle();
  printf("test_supervisor_heap: not on trial the verdict is a restart after %d s\n", held);
}

int main(void)
{
  s_vm.app = VM_APP_RUNNING;
  supervisor_init();
  assert(s_watch != NULL);
  a_leak_in_the_window_holds_the_pass_then_fails_it();
  a_recovered_heap_releases_the_pass();
  a_sample_showing_room_releases_the_pass();
  outside_the_window_and_at_a_restart_nothing_waits();
  not_on_trial_the_verdict_is_a_restart();
  printf("test_supervisor_heap: all passed\n");
  return 0;
}
