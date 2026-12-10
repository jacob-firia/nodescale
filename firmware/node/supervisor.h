// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* supervisor — the application's lifecycle, as AppMain sees it
 * (TheoryOfOps.md 5.8).
 *
 * Watches the VM's heartbeat: 30 s without one raises KeyboardInterrupt in the
 * VM; 5 s more and the chip reboots, the one application fault that costs a
 * mesh drop. Soft-restarts an application that crashed, ended or hung, with
 * backoff. Adds the `app` and `py` commands to the CLI.
 */
#pragma once

// Start the VM task and the heartbeat watch, and register the commands. Call
// from app_start(), after cli_init().
void supervisor_init(void);
