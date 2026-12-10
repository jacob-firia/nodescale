// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* antenna — the 2.4 GHz antenna switch.
 *
 * Port 0 is the board's default antenna, selected at boot; port 1 the
 * switch's other throw. Which antenna each is, and the pin and level that
 * select them, are the board's (its board/antenna_config.h): on the WP2,
 * PA00 high is the on-board F antenna and low the U.FL J6.
 */
#pragma once
#include <stdint.h>

// Drive the switch to port 0. Call before the radio stacks start (app_init()):
// left undriven the switch floats and the radio hears through neither throw.
void antenna_init(void);

void antenna_select(uint8_t port);
uint8_t antenna_port(void);
