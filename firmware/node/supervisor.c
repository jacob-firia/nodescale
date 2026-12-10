// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The application supervisor (supervisor.h).

#include "supervisor.h"
#include "app.h"
#include "app_area.h"
#include "app_log.h"
#include "bundle_mgr.h"
#include "cli.h"
#include "console.h"
#include "fault.h"
#include "features.h"
#include "fs_layout.h"
#include "heap_guard.h"
#include "hold_plan.h"
#include "nv_keys.h"
#include "nvm3_default.h"
#include "reset.h"
#include "safe_out.h"
#include "vm.h"
#include "log_ring.h"
#include <stdio.h>
#include <string.h>

#define WATCH_PERIOD_MS        1000
#define HEARTBEAT_TIMEOUT_S    30   // then KeyboardInterrupt
#define INTERRUPT_GRACE_S      5    // then reboot

// Restart after a failure: at once the first time, then RESTART_BASE_S
// doubling to RESTART_CAP_S, for ever. RESTART_CLEAN_S of running without one
// starts the count again.
#define RESTART_BASE_S         5
#define RESTART_CAP_S          300
#define RESTART_CLEAN_S        600

// Heap low (heap_guard.h): a collection that leaves less than HEAP_LOW_FREE
// bytes free, or no free block of HEAP_LOW_BLOCK, and nothing since showing
// more, for HEAP_LOW_S (or the restart backoff, when longer) restarts the
// application. The backstop for a leak or a fragmented heap
// (TheoryOfOps.md 11): a restart sweeps it clean.

static uint32_t s_last_beat;
static uint32_t s_still_s;   // seconds the heartbeat has not moved

static uint32_t s_failures;      // in a row: the backoff's exponent
static uint32_t s_clean_s;       // seconds running since the last failure
static uint32_t s_ending;        // vm.restarts of the ending already handled, + 1
static uint32_t s_restart_in_s;  // a restart is due in this many seconds, + 1 (0: none)
static bool s_held;              // app stop: no restart until it runs again
static uint32_t s_gc_seen;       // vm.gc_collections already looked at
static uint32_t s_heap_low_s;    // seconds the heap has been low, + 2 (0: not low)

// The crash-loop rule (hold_plan.h): the safe hold in a crash-looping
// application's place, and its hourly retry. Forgotten at an install, `app
// restart` or a new goal, and at a reboot.
static hold_plan_t s_hold;
static char s_hold_goal[APP_ID_CHARS];   // app.set as the loop last saw it

// Application failures on this node, kept across reboots (NV_KEY_APP_CRASHES)
// for app.crashCnt and app.exc, and the VM's count already taken into it.
typedef struct {
  uint32_t count;
  char last[VM_EXC_LEN];
} crash_nv_t;

static crash_nv_t s_crashes;
static uint32_t s_vm_failures;

static void publish_crashes(void)
{
  app_properties_t *a = features_get_app();
  a->crashCnt = s_crashes.count > UINT16_MAX ? UINT16_MAX : (uint16_t)s_crashes.count;
  (void)snprintf(a->exc, sizeof a->exc, "%s", s_crashes.last);
}

static void load_crashes(void)
{
  uint32_t type;
  size_t len;
  if (nvm3_getObjectInfo(nvm3_defaultHandle, NV_KEY_APP_CRASHES, &type, &len) != ECODE_NVM3_OK ||
      len != sizeof s_crashes ||
      nvm3_readData(nvm3_defaultHandle, NV_KEY_APP_CRASHES, &s_crashes, sizeof s_crashes) != ECODE_NVM3_OK) {
    memset(&s_crashes, 0, sizeof s_crashes);
  }
  s_crashes.last[sizeof s_crashes.last - 1] = '\0';
  publish_crashes();
}

static uint32_t backoff_s(uint32_t failures)
{
  if (failures <= 1) {
    return 0;
  }
  uint32_t s = RESTART_BASE_S;
  for (uint32_t i = 2; i < failures && s < RESTART_CAP_S; i++) {
    s *= 2;
  }
  return s < RESTART_CAP_S ? s : RESTART_CAP_S;
}

// How long the heap may stay low: HEAP_LOW_S, or the backoff the next
// failure in a row would wait, so a leak restarts no faster than a crash loop.
static uint32_t heap_low_limit_s(void)
{
  uint32_t s = backoff_s(s_failures + 1);
  return s > HEAP_LOW_S ? s : HEAP_LOW_S;
}

static void record_failures(uint32_t n, const char *exc)
{
  s_crashes.count += n;
  (void)snprintf(s_crashes.last, sizeof s_crashes.last, "%s", exc);
  Ecode_t ec = nvm3_writeData(nvm3_defaultHandle, NV_KEY_APP_CRASHES, &s_crashes, sizeof s_crashes);
  if (ec != ECODE_NVM3_OK) {
    core_log(APP_LOG_LEVEL_WARNING, "App: the failure count was not recorded (0x%lx)\n", (unsigned long)ec);
  }
  publish_crashes();
  core_log(APP_LOG_LEVEL_ERROR, "ERROR: App: %s; %lu failures on this node\n", s_crashes.last,
                (unsigned long)s_crashes.count);
}

// Every failure the VM counted, whoever restarts after it (a trial's
// rollback included): one NV write each, at most one a backoff interval
// once a crash loop settles.
static void take_failures(const vm_status_t *vm)
{
  uint32_t n = vm->failures - s_vm_failures;
  if (n != 0) {
    s_vm_failures = vm->failures;
    record_failures(n, vm->exc);
  }
}

static const char *state_name(vm_app_state_t s)
{
  switch (s) {
    case VM_APP_RUNNING: return "running";
    case VM_APP_EXITED:  return "exited";
    case VM_APP_STOPPED: return "stopped";
    case VM_APP_CRASHED: return "crashed";
    case VM_APP_HUNG:    return "hung";
    default:             return "none";
  }
}

static bool is_failure(vm_app_state_t s)
{
  return s == VM_APP_CRASHED || s == VM_APP_EXITED || s == VM_APP_HUNG;
}


// The restart policy (TheoryOfOps.md 5.8 item 4), once a second. A trial
// or an install is the bundle manager's to end, and a REPL on the console is
// someone at work: neither is restarted under them.
static void keep_up(const vm_status_t *vm)
{
  if (vm->app == VM_APP_RUNNING) {
    s_held = false;   // started again, by app restart, an install or Ctrl-D
    s_restart_in_s = 0;
    if (s_clean_s < RESTART_CLEAN_S && ++s_clean_s == RESTART_CLEAN_S && s_failures != 0) {
      app_log_info("App: running %u s without a failure; the restart backoff is reset\n", RESTART_CLEAN_S);
      s_failures = 0;
    }
    return;
  }
  if (!is_failure(vm->app)) {
    s_restart_in_s = 0;
    return;
  }
  if (vm->restart_pending || bundle_mgr_busy() || bundle_mgr_trial()) {
    // Someone else restarts it (the trial's rollback, an install, app
    // restart): this ending is not ours to count.
    s_ending = vm->restarts + 1;
    s_restart_in_s = 0;
    return;
  }
  if (s_ending != vm->restarts + 1) {   // a new ending
    s_ending = vm->restarts + 1;
    s_clean_s = 0;
    s_failures++;
    uint32_t wait = backoff_s(s_failures);
    s_restart_in_s = wait + 1;
    if (hold_plan_failed(&s_hold, bundle_mgr_holding())) {
      bundle_mgr_crash_loop(true, true);   // before the restart reads it
      core_log(APP_LOG_LEVEL_WARNING,
                    "App: main.py %s, %u failures in a row: the safe hold runs in its place in %lu s\n",
                    state_name(vm->app), HOLD_AFTER_FAILURES, (unsigned long)wait);
    } else {
      core_log(APP_LOG_LEVEL_WARNING, "App: main.py %s (failure %lu in a row); restarting in %lu s\n",
                    state_name(vm->app), (unsigned long)s_failures, (unsigned long)wait);
    }
  }
  if (s_restart_in_s == 0 || s_held || console_owner() == CONSOLE_VM) {
    return;
  }
  if (--s_restart_in_s == 0) {
    app_log_info("App: restarting after failure %lu\n", (unsigned long)s_failures);
    vm_restart();
  }
}

// The heap-low restart, once a second while the application runs. A
// collection says what the application holds; between collections the
// once-a-second sample counts garbage as used, so one showing enough is
// enough. A failure like any other: counted, in app.exc, alarmed, and one
// more in a row for the backoff.
static void watch_heap(const vm_status_t *vm)
{
  bool collected = vm->gc_collections != s_gc_seen;
  s_gc_seen = vm->gc_collections;
  // On trial only in its window after ready(), where the trial fails instead.
  if (vm->app != VM_APP_RUNNING || vm->restart_pending ||
      ((bundle_mgr_busy() || bundle_mgr_trial()) && !bundle_mgr_trial_window())) {
    s_heap_low_s = 0;
    return;
  }
  bool low = heap_guard_low(vm->gc_free_after_gc, vm->gc_max_free_after_gc);
  if (collected && low) {
    if (s_heap_low_s == 0) {
      s_heap_low_s = 1;
      core_log(APP_LOG_LEVEL_WARNING,
                    "App: GC heap low after a collection: %lu free, largest block %lu; restarting in %lu s\n",
                    (unsigned long)vm->gc_free_after_gc, (unsigned long)vm->gc_max_free_after_gc,
                    (unsigned long)heap_low_limit_s());
    }
  } else if (s_heap_low_s != 0 &&
             (collected || !heap_guard_low(vm->gc_free, vm->gc_max_free))) {
    s_heap_low_s = 0;
    app_log_info("App: GC heap recovered\n");
  }
  if (s_heap_low_s == 0 || s_heap_low_s++ <= heap_low_limit_s()) {
    return;
  }
  uint32_t low_s = s_heap_low_s - 2;
  s_heap_low_s = 0;
  s_failures++;
  s_clean_s = 0;
  char exc[VM_EXC_LEN];
  (void)snprintf(exc, sizeof exc, "heap low: %lu free, largest block %lu", (unsigned long)vm->gc_free_after_gc,
                 (unsigned long)vm->gc_max_free_after_gc);
  record_failures(1, exc);
  if (bundle_mgr_trial()) {
    bundle_mgr_trial_heap_low();
    return;
  }
  core_log(APP_LOG_LEVEL_WARNING, "App: restarting: the GC heap stayed low for %lu s (failure %lu in a row)\n",
                (unsigned long)low_s, (unsigned long)s_failures);
  vm_restart();
}

// The crash loop forgotten, from AppMain, before anything restarts the VM.
static void forget_loop(void)
{
  hold_plan_reset(&s_hold);
  bundle_mgr_crash_loop(false, false);
}

// The crash-loop rule's second (hold_plan.h): an install or a new goal
// forgets the loop; the hour's retry restarts the application in the hold's
// place; a hold that runs over an installed application the rule no longer
// wants held gives way to it; app.holdTry and the bundle manager's view are
// kept current.
static void watch_loop(const vm_status_t *vm)
{
  app_properties_t *a = features_get_app();
  if (bundle_mgr_busy() || strcmp(s_hold_goal, a->set) != 0) {
    if (hold_plan_looping(&s_hold)) {
      app_log_info("App: a new bundle or goal; the crash loop is forgotten\n");
    }
    forget_loop();
    (void)snprintf(s_hold_goal, sizeof s_hold_goal, "%s", a->set);
  }
  bool running = vm->app == VM_APP_RUNNING && !vm->restart_pending;
  bool app_running = running && !bundle_mgr_holding();
  bool may_restart = !vm->restart_pending && !bundle_mgr_busy() && !bundle_mgr_trial() && !s_held &&
                     console_owner() != CONSOLE_VM;
  if (hold_plan_wanted(&s_hold) && app_running) {
    // Asked for, and _boot.py ran the application: there is no hold to run.
    hold_plan_no_hold(&s_hold);
    core_log(APP_LOG_LEVEL_WARNING, "App: no safe hold to run; the application is restarted as before\n");
  }
  bool was_looping = hold_plan_looping(&s_hold);
  if (hold_plan_second(&s_hold, app_running, may_restart)) {
    bundle_mgr_crash_loop(false, true);   // before the restart reads it
    s_failures = 0;
    s_restart_in_s = 0;
    core_log(APP_LOG_LEVEL_WARNING, "App: the safe hold gives the application another run (%u since it began looping)\n",
                  (unsigned)s_hold.tries);
    vm_restart();
  } else if (running && bundle_mgr_holding() && !hold_plan_wanted(&s_hold) && a->cur[0] != '\0' && may_restart) {
    // The hold runs over an installed application nothing holds any more
    // (the loop was forgotten with no install to restart the VM).
    app_log_info("App: the crash loop is forgotten; the application runs again\n");
    vm_restart();
  } else if (was_looping && !hold_plan_looping(&s_hold)) {
    app_log_info("App: running %u s again; the crash loop is over\n", HOLD_CLEAN_S);
  }
  a->holdTry = s_hold.tries;
  bundle_mgr_crash_loop(hold_plan_wanted(&s_hold), hold_plan_looping(&s_hold));
}

static void watch(void *arg)
{
  (void)arg;
  vm_status_t vm;
  vm_status(&vm);
  __atomic_thread_fence(__ATOMIC_ACQUIRE);   // vm.failures before vm.exc (vm.c)
  take_failures(&vm);
  keep_up(&vm);
  watch_loop(&vm);
  watch_heap(&vm);
  bundle_mgr_trial_heap_watch(s_heap_low_s != 0);   // a trial's pass waits for the guard's verdict

  uint32_t beat = vm_heartbeat();
  if (beat != s_last_beat) {
    s_last_beat = beat;
    s_still_s = 0;
    return;
  }
  s_still_s++;
  if (s_still_s == HEARTBEAT_TIMEOUT_S) {
    core_log(APP_LOG_LEVEL_WARNING, "VM: no heartbeat for %u s, interrupting\n",
                  HEARTBEAT_TIMEOUT_S);
    safe_out_all_safe("the VM hung");
    vm_interrupt_hung();
  } else if (s_still_s == HEARTBEAT_TIMEOUT_S + INTERRUPT_GRACE_S) {
    core_log(APP_LOG_LEVEL_ERROR, "VM: still stuck after KeyboardInterrupt, rebooting\n");
    reset_reboot("VM stuck");
  }
}

static void cmd_app(int argc, char *argv[])
{
  if (argc >= 2 && strcmp(argv[1], "restart") == 0) {
    s_held = false;
    forget_loop();
    vm_restart();
    printf("\r\nrestarting the application");
  } else if (argc >= 2 && strcmp(argv[1], "stop") == 0) {
    s_held = true;
    s_restart_in_s = 0;
    vm_interrupt();
    printf("\r\nstopping the application; it stays stopped until app restart");
  } else if (argc >= 2 && strcmp(argv[1], "install") == 0) {
    bundle_mgr_cli_install(argc - 1, argv + 1);
  } else if (argc >= 2 && strcmp(argv[1], "rollback") == 0) {
    s_held = false;   // a restart, as app restart's
    forget_loop();
    bundle_mgr_cli_rollback();
  } else {
    vm_status_t vm;
    vm_status(&vm);
    printf("\r\napp: %s, directory %s, soft restarts %lu",
           state_name(vm.app), vm.app_dir[0] ? vm.app_dir : "(none)",
           (unsigned long)vm.restarts);
    if (s_held) {
      printf("\r\nheld by app stop: not restarted until app restart");
    } else if (s_restart_in_s != 0) {
      printf("\r\nrestarting in %lu s (failure %lu in a row)", (unsigned long)(s_restart_in_s - 1),
             (unsigned long)s_failures);
    } else if (s_failures != 0) {
      printf("\r\nfailures in a row %lu; the backoff resets after %u s running", (unsigned long)s_failures,
             RESTART_CLEAN_S);
    }
    if (s_heap_low_s != 0) {
      printf("\r\nGC heap low for %lu s: restarting at %lu s unless it recovers", (unsigned long)(s_heap_low_s - 2),
             (unsigned long)heap_low_limit_s());
    }
    if (s_crashes.count != 0) {
      printf("\r\nfailures on this node %lu, the last: %s", (unsigned long)s_crashes.count, s_crashes.last);
    }
    if (hold_plan_wanted(&s_hold)) {
      printf("\r\ncrash loop: the safe hold runs; the application's next run in %lu s (run %u)",
             (unsigned long)(HOLD_RETRY_S - s_hold.hold_s), (unsigned)s_hold.tries + 1);
    } else if (hold_plan_looping(&s_hold)) {
      printf("\r\ncrash loop: the application's run %u; %u failures in a row hold it again",
             (unsigned)s_hold.tries, HOLD_AFTER_FAILURES);
    } else if (bundle_mgr_holding()) {
      printf("\r\nthe safe hold runs: no application can");
    }
    bundle_mgr_show();
    fs_layout_show();
    app_area_show();
  }
}

// `fs format`: the remote recovery for a file system that mounts but is
// wrong, and the factory's clean slate. It remakes the file system: the
// application's files and /data go, but its image stays in the slot; a
// code-only application runs again from it, and app.set brings back the rest.
static void cmd_fs(int argc, char *argv[])
{
  if (argc >= 2 && strcmp(argv[1], "format") == 0) {
    if (bundle_mgr_busy()) {
      printf("\r\nbusy: a bundle is being installed");
      return;
    }
    fs_layout_request_format();
    vm_restart();
    printf("\r\nformatting the file system; restarting the application");
    return;
  }
  fs_layout_show();
  printf("\r\nfs format: erase it at a VM restart");
}

// `py <statement>` itself is the CLI's (cli.c): it runs beside the application.
static void cmd_py(int argc, char *argv[])
{
  (void)argc;
  (void)argv;
  printf("\r\npy <statement>: runs in __main__");
}

// The REPL stops main.py and holds the USB console: never over the mesh, where
// it would leave the application stopped with no one to type (5.7).
static void cmd_repl(int argc, char *argv[])
{
  (void)argc;
  (void)argv;
  if (cli_capturing()) {
    printf("\r\nrepl: USB only; use py <statement>");
    return;
  }
  printf("\r\nPython REPL: Ctrl-D soft-restarts the application, Ctrl-X returns here\r\n");
  console_give_to_vm(false);
  vm_attach_console();
}

void supervisor_init(void)
{
  cli_register("app", cmd_app, "app [restart|stop|install [<app> <ver>]|rollback]");
  cli_register("py", cmd_py, "py <statement>");
  cli_register("repl", cmd_repl, "Python REPL (stops the app)");
  cli_register("fault", fault_cli, "last fault");
  cli_register("fs", cmd_fs, "fs [format]");
  bundle_mgr_init();
  fs_layout_init();
  app_area_init();
  load_crashes();
  vm_start();
  s_last_beat = vm_heartbeat();
  register_periodic_event(watch, WATCH_PERIOD_MS);
}
