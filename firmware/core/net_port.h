// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* net_port — the UDP-level seam between node code and a network stack.
 *
 * Everything a node says to its gateway is a UDP datagram: the advertisement
 * it listens for, the registration it sends, and the CoAP requests and replies
 * of the RPC channel (CoAP is encoded by core itself, see coap_server.h). So
 * the only thing core needs from a network stack is IPv6 UDP, the node's
 * link-layer identity, a signal when the link comes and goes, and whether the
 * node is routable yet. Each stack (Wi-SUN, OpenThread, host POSIX sockets)
 * implements this header once in its own adapter; nothing in core names a
 * stack.
 *
 * Threading contract: every callback an adapter makes (datagram receive and
 * link state) runs in the application task (the same context as core_post()
 * handlers), never in a stack or ISR context. All functions here must be
 * called from that task too.
 */

#ifndef NET_PORT_H
#define NET_PORT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** An IPv6 address, network byte order. */
typedef struct {
  uint8_t bytes[16];
} net_addr_t;

/** Where the node is in getting onto the network. */
typedef enum {
  NET_LINK_DOWN,     /* not attached, or attachment lost */
  NET_LINK_JOINING,  /* attaching: discovery, authentication, configuration */
  NET_LINK_ROUTING,  /* attached, routes to the border router being set up */
  NET_LINK_UP,       /* routable: the gateway can be reached */
} net_link_state_t;

/**
 * Link state callback.
 *
 * @p rejoined is true on the NET_LINK_UP that follows a loss of the link.
 * Endpoints may have stopped receiving across the loss; their owners should
 * net_udp_reopen() them.
 */
typedef void (*net_link_cb_t)(net_link_state_t state, bool rejoined, void *ctx);

/**
 * Start the stack and begin attaching to the network, which the adapter then
 * keeps attached (retrying as long as it takes).
 *
 * @return 0 on success, negative on failure.
 */
int net_port_init(net_link_cb_t link_cb, void *ctx);

/** The current link state. */
net_link_state_t net_link_state(void);

/**
 * Whether the node can carry unicast to and from the gateway now: what
 * registration waits for. True whenever net_link_state() is NET_LINK_UP. An
 * adapter may answer true earlier, while its routes are still settling, once
 * the node holds a routable address and a next hop: a Wi-SUN relay can sit in
 * CONFIGURE_ROUTING for hours with a global address and a parent, carrying its
 * children's traffic, and the gateway must be able to poll it there.
 */
bool net_is_routable(void);

/** The node's EUI-64, its identity to the gateway. */
void net_get_eui64(uint8_t eui64[8]);

/** An open UDP endpoint. */
typedef struct net_udp *net_udp_t;

/**
 * Datagram receive callback.
 *
 * @p data is valid only for the duration of the call: copy anything kept.
 * @p hop_limit is the received IPv6 hop limit, or -1 when the stack does not
 * report it.
 */
typedef void (*net_udp_rx_cb_t)(net_udp_t udp, const net_addr_t *src, uint16_t src_port,
                                const uint8_t *data, size_t len, int hop_limit, void *ctx);

/**
 * Open a UDP endpoint.
 *
 * @param port       Local port to bind, or 0 for a send-only endpoint on an
 *                   ephemeral port (no receive callback is ever made).
 * @param hop_limit  Hop limit for datagrams this endpoint sends (unicast and
 *                   multicast), or 0 to keep the stack's default.
 * @param rx_cb      Receive callback; may be NULL for a send-only endpoint.
 * @param ctx        Passed back to @p rx_cb.
 * @return The endpoint, or NULL on failure (logged by the adapter).
 */
net_udp_t net_udp_open(uint16_t port, uint8_t hop_limit, net_udp_rx_cb_t rx_cb, void *ctx);

/**
 * Rebuild an endpoint's underlying socket with the same port, hop limit and
 * callback. Recovers reception a stack stopped delivering (Wi-SUN sockets can
 * go deaf across a rejoin). The handle stays valid either way.
 *
 * @return 0 on success, negative on failure (the endpoint then receives
 *         nothing until a later reopen succeeds).
 */
int net_udp_reopen(net_udp_t udp);

/** Close an endpoint and release its handle. NULL is a no-op. */
void net_udp_close(net_udp_t udp);

/**
 * Send one datagram.
 *
 * @return 0 when the stack accepted the whole datagram, negative otherwise.
 */
int net_udp_sendto(net_udp_t udp, const net_addr_t *dst, uint16_t dst_port,
                   const uint8_t *data, size_t len);

#ifdef __cplusplus
}
#endif

#endif /* NET_PORT_H */
