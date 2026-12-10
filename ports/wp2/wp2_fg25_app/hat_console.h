// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* hat_console — the console of the hat build (WP2_HAT_CONSOLE): EUSART0 on the
 * Pi UART pins of the 40-pin header (TX PA08, RX PA09), the link the Wi-SUN
 * RCP uses, for a WP2 docked on a Pi with no USB cable to it, such as a test
 * fixture's reference board. The standalone image leaves these pins
 * floating; this build drives TX. */
#pragma once
#include "sl_iostream.h"

// Initialise EUSART0 and return its stream, for uart_console_init_stream().
sl_iostream_t *hat_console_init(void);
