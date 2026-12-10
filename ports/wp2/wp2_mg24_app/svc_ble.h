// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* svc_ble — the coprocessor link's ble service: AltBeacon scanning and advertising,
 * nothing connection-oriented (TheoryOfOps.md 7.3).
 *
 * A scan matches AltBeacon frames against the FG25's filter and coalesces
 * them per beacon ID over each window, sending one `beacons` event per window
 * with anything heard, so the link carries a bounded report whatever the
 * beacons' advertising rate. Advertising sends one AltBeacon the FG25
 * describes. The application on the FG25 owns both; neither is in the core.
 */
#pragma once

#include <stdbool.h>
#include "qcbor/qcbor_decode.h"

// Handle a ble request. Returns false when @p cmd is not one of the service's.
bool svc_ble_handle(const char *cmd, QCBORDecodeContext *args);

// A new FG25 session: stop scanning and advertising.
void svc_ble_reset_client(void);
