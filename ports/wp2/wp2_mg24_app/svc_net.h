// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* svc_net — the coprocessor link's net service: OpenThread as a full Thread device,
 * served to the FG25 as a UDP proxy (TheoryOfOps.md 7.2).
 *
 * The FG25 runs the gateway protocol; here are only the stack, the network
 * credentials it joins with (by name and the default key, or an active
 * dataset), the UDP endpoints the FG25 opens and where the node sits in the
 * mesh. OpenThread runs in its own task and calls back from there; nothing
 * is sent on the link from that task: received datagrams, role changes and
 * CLI output are handed to AppMain, which sends them.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "qcbor/qcbor_decode.h"

// Register OpenThread's callbacks. Call from app_start() before
// link_server_init(); the instance exists already (sl_ot_create_instance()).
void svc_net_init(void);

// Handle a net request. Returns false when @p cmd is not one of the service's.
bool svc_net_handle(const char *cmd, QCBORDecodeContext *args);

// A new FG25 session: close every endpoint it held. Thread stays as it is.
void svc_net_reset_client(void);

// The MG24's factory EUI-64, its identity on Thread.
void svc_net_get_eui64(uint8_t eui64[8]);
