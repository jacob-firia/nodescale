// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* bundle_mgr — installing an application bundle (TheoryOfOps.md 6.3, 5.8).
 *
 * The bundle (core/ota/bundle.h) is staged in the image slot like a firmware
 * image: by the unicast download (core/ota/fw_fetch.h) of the goal app.set
 * names, or ahead of time by a multicast campaign the node is enrolled in
 * (app.set "-<app>@<version>", core/ota/mfota_asm.h), after which a goal
 * naming the staged bundle installs it with no download. Then, on
 * AppMain: its header is parsed and checked against this core (nodescale's API
 * version, the .mpy format), and its SHA-256 over the slot in slices. The slot
 * is leased and the VM restarted; the frozen installer (mp/modules/_install.py)
 * writes the bundle from the slot into the application's image at the slot's
 * top (a ROMFS image, mounted at /apps/app; app_area.h) before boot.py,
 * keeping the application that ran as the rollback copy, and the VM starts
 * the new one under the trial: the application has the bundle's trial seconds
 * to call nodescale.sys.ready() without main.py crashing or ending. ready() ends
 * the trial; a failure (or a reboot before ready()) restarts the VM, which
 * restores the copy.
 * The node stays on the network throughout.
 *
 * Two tasks share the state: AppMain, which runs the install, the trial's
 * clock and the console, and the VM task, whose calls marked "VM task" are
 * nodescale._bundle's (mp/modnodescale_bundle.c) and nodescale.nv's. They write it too:
 * the install's start and outcome, the trial's flags, and the NV records'
 * owner and staging (nv_stage.h). One mutex of bundle_mgr's own guards all
 * of it, and the NV records bundle_mgr writes: the trial's, the failed
 * goal's, the pack's, and the staging's marks and moves (the application's
 * own nodescale.nv writes are not among them). The VM task's calls take it and
 * wait. AppMain never waits for it, so the gateway protocol and the watchdog
 * feed run whatever the VM task does: its tick skips a second, its handlers
 * run again 10 ms later, and its console commands answer busy while the VM
 * task holds it, which is for an NV move at most. A call that touches the data model
 * too takes the data model's lock after this one. The calls that read one
 * flag (bundle_mgr_busy(), bundle_mgr_trial(), bundle_mgr_install_pending()
 * and the like) take no lock, nor does bundle_mgr_lost(), which hands its
 * message to AppMain in a post.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "bundle.h"
#include "features.h"

void bundle_mgr_init(void);

/** `app install <app> <version>` downloads <app>-<version>.fpk from the
 *  gateway and installs it; `app install` installs the bundle the slot holds.
 *  Prints its answer, busy while the VM task holds the lock. AppMain. */
void bundle_mgr_cli_install(int argc, char *argv[]);

/** The `app` command's bundle lines, or a busy line while the VM task holds
 *  the lock. AppMain. */
void bundle_mgr_show(void);

/** Install the bundle staged in the slot, outside the goal: the USB update
 *  session's (usb_dfu.c), as `app install` with no arguments. The ordinary
 *  check, install, trial and rollback follow; a bundle that passes its trial
 *  drops a goal naming another. @return false if an install runs, the slot
 *  holds no bundle, or the VM task holds the lock. AppMain. */
bool bundle_mgr_install_staged(void);

/** `app rollback`: restore the rollback copy, the bundle that ran before the
 *  last install, and restart the VM there. No trial: it ran here before. A goal naming another bundle is dropped, or it
 *  would install that one straight back. Prints its answer, busy while the VM
 *  task holds the lock. AppMain. */
void bundle_mgr_cli_rollback(void);

/** The last install's outcome, as `app` shows it ("<app> <version> installed",
 *  "<app> <version> failed: <why>"), or "". */
const char *bundle_mgr_last(void);

/** A bundle is being fetched, checked, installed or tried. AppMain. */
bool bundle_mgr_busy(void);

/** A bundle is being installed, or app.set wants one that is not running and
 *  has not failed, or enrolls for one: a data file waits (data_fetch.h). */
bool bundle_mgr_goal_pending(void);

/** Why this core cannot run a bundle built for nodescale API @p api and .mpy
 *  version @p mpy (0: source only), written into @p why; false if it can.
 *  Any task. */
bool bundle_mgr_incompatible(uint32_t api, uint32_t mpy, char *why, size_t why_size);

/** The node lost the application it had, for @p err (APP_ERR_FS_FORMATTED,
 *  APP_ERR_DAMAGED, APP_ERR_INCOMPATIBLE): app.err says so while no other
 *  install outcome or running bundle replaces it. @p app and @p version name
 *  the bundle lost, or are empty. An incompatible bundle that is also the goal
 *  latches the goal failed at once, since fetching it again would fail the
 *  same check. Any task. */
void bundle_mgr_lost(app_err_t err, const char *why, const char *app, const char *version);

// ------------------------------------------------------------- VM task

/** This VM start is to unpack a bundle first. */
bool bundle_mgr_install_pending(void);

/** The verified bundle being installed, valid while install is pending. */
const bundle_info_t *bundle_mgr_info(void);

/** Its hash, 64 hex digits. */
const char *bundle_mgr_hash_hex(void);

/** The slot as memory, for the installer to read the files from. */
const uint8_t *bundle_mgr_slot(void);

/** The installer's outcome: @p ok, the image is written and on trial
 *  (/apps/next); otherwise @p why. VM task. */
void bundle_mgr_installed(bool ok, const char *why);

/** The rollback copy's bundle (empty strings for none), as _boot.py found
 *  it: what `app rollback` returns to. VM task. */
void bundle_mgr_previous(const char *app, const char *version);

/** This VM start is to restore the rollback copy. */
bool bundle_mgr_rollback_pending(void);

/** _boot.py's outcome of a rollback: @p ok, the copy, holding @p app
 *  @p version, is the image now; otherwise @p why. VM task. */
void bundle_mgr_rolled_back(bool ok, const char *why, const char *app, const char *version);

/** _boot.py's question at a VM start: whether to unpack a bundle first. An
 *  install that would drop or start on a passed trial's NV records not yet
 *  moved in is refused here instead, in the VM task (nv_stage_unsettled()).
 *  VM task. */
bool bundle_mgr_install_starts(void);

/** This VM start is a trial of /apps/next. */
bool bundle_mgr_trial(void);

/** A VM start begins: the next bundle_mgr_start_trial() answers afresh. The
 *  VM task. */
void bundle_mgr_vm_starts(void);

/** Whether this VM start runs /apps/next on trial, as first answered in it
 *  (_boot.py's trial()): the start runs as it chose even if a lost pass ends
 *  the trial before running(), whose "installed" reads the same answer. The
 *  VM task. */
bool bundle_mgr_start_trial(void);

/** The pack of the trial, or of the pass it left not yet moved in, into
 *  @p out (32 bytes, NV_STAGE_PACK_MAX), from NV: the one answer every reader
 *  of it takes. False, with the records' owner in @p out, when none is. VM
 *  task (nodescale.nv). */
bool bundle_mgr_trial_pack(char out[32]);

/** nodescale.sys.ready() during a trial: the trial's quiet window begins
 *  (trial_plan.h). The VM task. */
void bundle_mgr_trial_ready(void);

/** Just before the VM renames /apps/next to /apps/active: the pass is
 *  recorded, so a reset after the rename ends the trial passed. False, and
 *  no rename: the trial ended, the image on trial is not what runs, or NVM3
 *  refused the staged records' mark while a rollback copy is kept (the trial
 *  then fails; with no copy it passes unmarked). The VM task. */
bool bundle_mgr_trial_renaming(void);

/** A reset came after the rename and before the trial's end: the VM ends it
 *  as it starts the application (modnodescale_bundle_passed()). */
bool bundle_mgr_trial_pass_due(void);

/** The VM renamed /apps/next to /apps/active at the window's end
 *  (@p renamed), or could not. Renamed, the trial's pack owns the NV records
 *  from now (nv_stage.h). The VM task. */
void bundle_mgr_trial_passed(bool renamed);

/** On trial, after ready(): the quiet window, in which a heap-low restart
 *  fails the trial (supervisor.c). */
bool bundle_mgr_trial_window(void);

/** The GC heap stayed low in the trial's window: the trial fails and rolls
 *  back instead of the usual restart. AppMain. */
void bundle_mgr_trial_heap_low(void);

/** Once a second, the heap guard's state: @p low while it counts a low heap
 *  in the trial's window. The pass waits until it is not (trial_check()):
 *  the guard's HEAP_LOW_S is longer than the window it would act in. */
void bundle_mgr_trial_heap_watch(bool low);

/** What the running application directory's bundle.json says, as _boot.py
 *  found it (empty strings for none); whether /apps/dev is there (app.dev);
 *  whether the application's app.json names networks this node's is not
 *  among (app.wrongNet); and whether the safe hold runs in the application's
 *  place (/apps/hold, AppPartitions.md 10.4: app.sta APP_STA_HOLD). VM
 *  task. */
void bundle_mgr_running(const char *app, const char *version, const char *hash, bool dev, bool wrong_net,
                        bool hold);

/** The safe hold is what this VM start runs. Any task. */
bool bundle_mgr_holding(void);

/** The supervisor's crash-loop rule (hold_plan.h), once a second: @p wanted,
 *  the next VM start runs the safe hold in the application's place
 *  (_bundle.hold()); @p looping, a crash loop is held or being retried
 *  (app.err APP_ERR_CRASH_LOOP). AppMain. */
void bundle_mgr_crash_loop(bool wanted, bool looping);

/** _bundle.hold(): whether _boot.py is to run the safe hold in the
 *  application's place. The VM task. */
bool bundle_mgr_hold_wanted(void);

/**
 * An application starts: the VM task, before main.py. @p pack is its bundle's
 * (TheoryOfOps.md 5.3) and @p required the core sets it needs. If the last application
 * started was of another pack, its registered sets are dropped, since a key
 * may mean another set in another pack. app.pack reports @p pack, and the
 * required sets are enabled on top of the operator's mask. NV keeps the
 * registered sets' records for one pack: @p installed (not on trial) makes
 * @p pack that one now, deleting another's; on a trial, passing it does.
 */
void bundle_mgr_app_started(const char *pack, uint32_t required, bool installed);

/** The pack an application started from /apps/dev runs as, its app.json
 *  naming @p pack: one that names none runs as the installed pack (NV's
 *  records' owner), whose records and sets stay; one that names another
 *  pack switches to it, as a developer means, with a WARNING naming both. VM
 *  task. */
const char *bundle_mgr_dev_pack(const char *pack);
