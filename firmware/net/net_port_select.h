// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* net_port_select — one image, several network adapters (TheoryOfOps.md 5.6).
 *
 * core/net_port.h is the node's one network interface. An image that links
 * more than one adapter (wp2_fg25_app: Wi-SUN and Thread) implements it here,
 * forwarding each call to the adapter chosen at boot from NV configuration;
 * each adapter exports its functions as a net_port_ops_t rather than defining
 * net_port.h's symbols itself. Before an adapter is chosen the network is
 * down: net_port_init() fails and nothing opens.
 */

#ifndef NET_PORT_SELECT_H
#define NET_PORT_SELECT_H

#include "net_port.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
  /** The mesh's name: the word `net use` takes (net_mesh.h). */
  const char *name;
  int (*init)(net_link_cb_t link_cb, void *ctx);
  net_link_state_t (*link_state)(void);
  bool (*is_routable)(void);
  void (*get_eui64)(uint8_t eui64[8]);
  net_udp_t (*udp_open)(uint16_t port, uint8_t hop_limit, net_udp_rx_cb_t rx_cb, void *ctx);
  int (*udp_reopen)(net_udp_t udp);
  void (*udp_close)(net_udp_t udp);
  int (*udp_sendto)(net_udp_t udp, const net_addr_t *dst, uint16_t dst_port, const uint8_t *data, size_t len);
} net_port_ops_t;

/** Choose the adapter net_port.h forwards to. Once, before net_port_init(). */
void net_port_select(const net_port_ops_t *ops);

#ifdef __cplusplus
}
#endif

#endif /* NET_PORT_SELECT_H */
