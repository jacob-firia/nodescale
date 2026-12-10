// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* node_contact — when a node's "registered" stops being a fact.
 *
 * The gateway reaches a node on two independent paths: a multicast
 * advertisement every NODE_ADV_PERIOD_MS, and unicast requests (polls,
 * commands) once per fleet sweep. They fail independently — a listen socket
 * gone deaf across a rejoin, an advertiser down while the poller runs,
 * multicast not reaching a node that unicast still reaches — so every "are we
 * in contact?" decision reads both clocks.
 *
 * A pure header: every function is a total function of its arguments, so
 * tests/test_node_contact.c compiles it on the host with no stubs.
 */

#ifndef NODE_CONTACT_H
#define NODE_CONTACT_H

#include <stdbool.h>
#include <stdint.h>

/* The registration latch goes stale once the node has heard nothing from the
 * gateway on EITHER path: no advertisement for NODE_REGISTERED_STALE_MS and no
 * inbound request for NODE_REGISTERED_REQUEST_STALE_MS. Each bound is about
 * ten of its own cadence. The gateway advertises every NODE_ADV_PERIOD_MS
 * nominally, but deep in a mesh the mean interval a node sees runs well above
 * that, with bursty loss, so a 100 s advertisement gap alone is routine and
 * must not by itself unregister a node the gateway is polling. The gateway
 * polls each node once per fleet sweep, which takes minutes on a large site,
 * so the request bound is sized in minutes. A node that has heard neither for
 * those bounds has lost contact by any definition, and its next advertisement
 * re-sends registration. */
#define NODE_ADV_PERIOD_MS               10000U
#define NODE_REGISTERED_STALE_FACTOR     10U
#define NODE_REGISTERED_STALE_MS         (NODE_ADV_PERIOD_MS * NODE_REGISTERED_STALE_FACTOR)
#define NODE_REGISTERED_REQUEST_STALE_MS (10U * 60U * 1000U)

/* Whether a "registered" latch is still believable: stale only when both the
 * advertisement clock and the request clock have run past their own bounds. */
static inline bool node_contact_stale(uint32_t adv_age_ms, uint32_t request_age_ms)
{
  return adv_age_ms > NODE_REGISTERED_STALE_MS && request_age_ms > NODE_REGISTERED_REQUEST_STALE_MS;
}

#endif /* NODE_CONTACT_H */
