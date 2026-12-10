// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* sys_core — the system commands (TheoryOfOps.md 5.7).
 *
 * `version`: both chips' firmware and the build. `sys`: status, and `sys
 * reboot`. `os`: each task's stack. `nv`: NVM3's state and its objects; `nv
 * reset` erases all of NVM3 and reboots. The names and layout hold still,
 * since tools read them (console_contract.h). Runs in AppMain.
 * `version` never waits for the data model's lock: while an application
 * holds it (dm.batch()) it gives DM_CORE_BUSY_REPLY alone. `sys` waits at
 * most SYS_CORE_LOCK_MS for it, then prints every line that needs no data
 * model and marks the data model's fields busy.
 */
#pragma once

#define SYS_CORE_LOCK_MS 100   // the longest `sys` holds AppMain for the lock

// Register the commands. AppMain, before cli_init().
void sys_core_init(void);
