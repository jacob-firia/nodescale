// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* net_port.h, forwarded to the adapter chosen at boot (net_port_select.h). */

#include "net_port_select.h"

#include <string.h>

static const net_port_ops_t *s_ops;

void net_port_select(const net_port_ops_t *ops)
{
  s_ops = ops;
}

int net_port_init(net_link_cb_t link_cb, void *ctx)
{
  return s_ops != NULL ? s_ops->init(link_cb, ctx) : -1;
}

net_link_state_t net_link_state(void)
{
  return s_ops != NULL ? s_ops->link_state() : NET_LINK_DOWN;
}

bool net_is_routable(void)
{
  return s_ops != NULL && s_ops->is_routable();
}

void net_get_eui64(uint8_t eui64[8])
{
  if (s_ops != NULL) {
    s_ops->get_eui64(eui64);
  } else {
    memset(eui64, 0, 8);
  }
}

net_udp_t net_udp_open(uint16_t port, uint8_t hop_limit, net_udp_rx_cb_t rx_cb, void *ctx)
{
  return s_ops != NULL ? s_ops->udp_open(port, hop_limit, rx_cb, ctx) : NULL;
}

int net_udp_reopen(net_udp_t udp)
{
  return s_ops != NULL ? s_ops->udp_reopen(udp) : -1;
}

void net_udp_close(net_udp_t udp)
{
  if (s_ops != NULL) {
    s_ops->udp_close(udp);
  }
}

int net_udp_sendto(net_udp_t udp, const net_addr_t *dst, uint16_t dst_port, const uint8_t *data, size_t len)
{
  return s_ops != NULL ? s_ops->udp_sendto(udp, dst, dst_port, data, len) : -1;
}
