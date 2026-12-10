// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* Thread through the coprocessor — net_port.h over the coprocessor link's net
 * service (TheoryOfOps.md 5.6, 7.2).
 *
 * OpenThread runs on the coprocessor as a full Thread device; this
 * adapter is a thin translation: endpoints become link handles, datagrams
 * udp_send and udp_rx messages, the link state the coprocessor's link
 * events. The node's identity on Thread is the coprocessor's EUI-64,
 * learned in the link's hello.
 *
 * The coprocessor can reset on its own. Each new link session
 * (coproc_link_client.h) replays ot_start and every open endpoint, and the link
 * comes back up with `rejoined` set, which makes the gateway protocol reopen
 * what it holds.
 */

#ifndef NET_THREAD_LINK_H
#define NET_THREAD_LINK_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "coproc_link.h"
#include "net_mesh.h"
#include "net_port_select.h"

#ifdef __cplusplus
extern "C" {
#endif

/** net_port.h over Thread on the coprocessor: net_port_select() it. */
extern const net_port_ops_t net_thread_link_port;

/** Thread as net_core runs it, for a board's net_meshes[] (net_thread_mesh.c). */
extern const net_mesh_t net_thread_mesh;

typedef struct {
  /** The network to join by name, as on Wi-SUN, at most COPROC_LINK_THREAD_NAME_MAX. */
  const char *network_name;
  /** An active dataset to join instead (TLVs), or NULL. */
  const uint8_t *dataset;
  size_t dataset_len;
} net_thread_link_config_t;

/** Set what the node joins. Copied. Call once, before net_port_init(). */
void net_thread_link_configure(const net_thread_link_config_t *config);

#define NET_THREAD_LINK_RLOC16_NONE  0xFFFEu
#define NET_THREAD_LINK_UNKNOWN      255u
#define NET_THREAD_LINK_RSSI_NONE    127

/** Where the node sits in the mesh, as the coprocessor reads it
 *  (the thrdnet set). */
typedef struct {
  bool valid;               /* false: no answer from the coprocessor */
  uint8_t role;             /* OpenThread's: 0 disabled, 1 detached, 2 child, 3 router, 4 leader */
  uint16_t rloc16;
  uint8_t ext_addr[8];
  uint16_t up_rloc16;       /* the parent, or the next hop to the border router */
  uint8_t up_ext_addr[8];
  uint8_t path_cost;        /* to the border router */
  int8_t up_rssi;           /* dBm; NET_THREAD_LINK_RSSI_NONE */
  uint8_t up_margin;        /* dB */
  uint16_t br_rloc16;       /* the border router found for the gateway address */
  uint32_t rx_dropped;      /* datagrams the coprocessor dropped (queue full, too large) */
  uint32_t tx_failed;       /* datagrams the coprocessor could not send */
} net_thread_link_state_t;

typedef void (*net_thread_link_state_cb_t)(const net_thread_link_state_t *state, void *ctx);

/**
 * Keep the coprocessor off Thread: send ot_stop now and at each new
 * link session. For a node whose network is not Thread. The coprocessor
 * does not reset with the main SoC: one left on Thread stays a router,
 * forwarding every MPL copy, after its node moves to Wi-SUN. Call once, at
 * boot, instead of net_port_init() on this port. Application task only.
 */
void net_thread_link_keep_off(void);

/**
 * Ask the coprocessor where the node sits. @p gateway is the gateway's
 * address, for finding the border router, or NULL. @p cb gets the answer, or
 * one with valid false. Application task only.
 */
void net_thread_link_read_state(const net_addr_t *gateway, net_thread_link_state_cb_t cb, void *ctx);

#ifdef __cplusplus
}
#endif

#endif /* NET_THREAD_LINK_H */
