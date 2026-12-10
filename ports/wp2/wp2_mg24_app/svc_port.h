// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* svc_port — the coprocessor link's port service: the header UART, relayed.
 *
 * The 40-pin header's MG24 UART (EUSART0, TX PA05, RX PA06, CTS PA07, RTS
 * PA08) carries core/uart_rpc frames to and from a board on the header. The
 * MG24 never reads them: the FG25 hands it each frame's payload (`port_send`)
 * and gets each received one back (`port_rx`), so the board's command set is
 * the FG25's and the board's business alone (core/coproc_link/coproc_link.h, port).
 * Closed, nothing is read or sent.
 */
#pragma once

#include <stdbool.h>
#include "qcbor/qcbor_decode.h"

// Open the header UART (closed until the FG25 asks). AppMain.
void svc_port_init(void);

// Handle a port request. Returns false when @p cmd is not one of the service's.
bool svc_port_handle(const char *cmd, QCBORDecodeContext *args);

// A new FG25 session: close the port.
void svc_port_reset_client(void);

// Read the header UART and relay whole frames. From link_server_poll().
void svc_port_poll(void);
