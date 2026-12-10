/* SPDX-License-Identifier: Apache-2.0
 * Copyright Firia, Inc. and NodeScale contributors */
/* The 2.4 GHz antenna switch (antenna.h) on the WP2: PA00, high for port 0,
 * the on-board F antenna; low for port 1, the U.FL J6 (ports/wp2/WP2Hardware.md,
 * MG24 pin 21). A board's file, in the image's board/: an image that
 * compiles antenna.c for another board brings its own. */
#pragma once

#define ANTENNA_SW_PORT      SL_GPIO_PORT_A
#define ANTENNA_SW_PIN       0
#define ANTENNA_PORT0_LEVEL  1
