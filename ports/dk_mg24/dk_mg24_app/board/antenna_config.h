/* SPDX-License-Identifier: Apache-2.0
 * Copyright Firia, Inc. and NodeScale contributors */
/* The 2.4 GHz antenna switch (wp2_mg24_app/antenna.h) on the BRD2606A: PA00
 * drives the kit's 1-to-2 RF switch between its two printed antennas, each
 * with a U.FL for conducted measurements. Port 0 is PA00 high. */
#pragma once

#define ANTENNA_SW_PORT      SL_GPIO_PORT_A
#define ANTENNA_SW_PIN       0
#define ANTENNA_PORT0_LEVEL  1
