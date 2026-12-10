// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* The Wi-SUN adapter's own seam between its files: what net_wisun.c lends
 * net_wisun_rf.c. Not for the node (net_wisun.h is). */

#ifndef NET_WISUN_PRIV_H
#define NET_WISUN_PRIV_H

#include "sl_wisun_types.h"

/**
 * Take the node off the mesh until a reboot, for the RF test: no join, no
 * join watchdog, and a disconnect if it was joined or joining. Fills @p phy
 * with the PHY the node joins on, which the test uses. Application task only.
 */
void net_wisun_hold_for_rf_test(sl_wisun_phy_config_t *phy);

#endif /* NET_WISUN_PRIV_H */
