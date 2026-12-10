// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* console_contract: console text that tools read.
 *
 * The console is for people, but a few of its lines are read by programs: the
 * gateway's network rename (node_name_reply.py, and the mock node's copy in
 * base_node.py) and other tools may match these prefixes. They are a wire
 * format: a change here breaks those readers and the devices already running
 * with them, so each one is kept exactly as it is, and printed only through
 * its name here. */
#pragma once

/* `wisun name`, bare: the stored Wi-SUN network name follows. */
#define CONSOLE_NETWORK_NAME  "Network Name: "

/* `sys`: why the chip last reset follows. */
#define CONSOLE_LAST_RESET    "Last reset: "

/* `version`'s first line: the two chips' versions, as the data model's
 * fwMainCur and fwCoprocCur hold them. */
#define CONSOLE_VERSION_LINE  "Firmware: main v%.1f, coproc v%.1f"
