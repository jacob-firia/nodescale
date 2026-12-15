// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* coproc_core — the coprocessor as the core sees it, through the coprocessor link.
 *
 * Each link session reports the coprocessor's version (node.fwCoprocCur) and
 * replays the stored 2.4 GHz antenna choice and transmit power
 * (node.txPwrCoproc, tx_power.h), so a coprocessor reset changes neither; a
 * change to the power during a session is sent within a second. The `coproc`
 * command shows the link and the coprocessor and drives it: reboot,
 * bootloader, antenna.
 */
#pragma once

// Register `coproc` and watch the link's sessions. Call from AppMain after
// coproc_link_client_init(), before cli_init().
void coproc_core_init(void);
