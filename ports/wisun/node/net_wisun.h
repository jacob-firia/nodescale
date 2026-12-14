// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* Wi-SUN adapter — what only a Wi-SUN device configures.
 *
 * The node-facing surface is core's net_port.h, which this adapter provides
 * as net_wisun_port (net_port_select.h); this header carries the Wi-SUN
 * specifics a device sets before joining (network name and size, where the
 * name persists) and the network-name accessors its CLI exposes.
 */

#ifndef NET_WISUN_H
#define NET_WISUN_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "net_mesh.h"
#include "net_port_select.h"

#ifdef __cplusplus
extern "C" {
#endif

/** The longest network name, without its terminator. */
#define NET_WISUN_NAME_MAX  32

/** Network size profiles: the connection parameters the node joins with,
 *  sized for the number of nodes it expects (sl_wisun_network_size_t). */
typedef enum {
  NET_WISUN_SIZE_SMALL = 1,
  NET_WISUN_SIZE_MEDIUM = 2,
  NET_WISUN_SIZE_LARGE = 3,
} net_wisun_size_t;

typedef struct {
  const char *default_network_name;  /* used until one is stored in NVM3 */
  uint8_t network_size;              /* net_wisun_size_t */
  uint32_t nv_key_network_name;      /* NVM3 key holding the stored name */
  int8_t tx_power_dbm;               /* the most the radio transmits, dBm */
  /**
   * ms since the gateway's last request reached the node (since boot if
   * none). The join watchdog holds its kick while this is inside the
   * window: a node the gateway is polling is carrying traffic, whatever its
   * join state. NULL: the watchdog never holds.
   */
  uint32_t (*gateway_request_age_ms)(void);
} net_wisun_config_t;

/** net_port.h over the Wi-SUN stack: net_port_select() it. */
extern const net_port_ops_t net_wisun_port;

/** Wi-SUN as net_core runs it, for a board's net_meshes[] (net_wisun_mesh.c). */
extern const net_mesh_t net_wisun_mesh;

/** Set the device's Wi-SUN configuration. Call once, before net_port_init(). */
void net_wisun_configure(const net_wisun_config_t *config);

/** The network name the node joins (loaded from NVM3 at net_port_init()). */
const char *net_wisun_get_network_name(void);

/** Store a new network name in NVM3. Takes effect on the next join. */
void net_wisun_set_network_name(const char *name);

/** The join watchdog's view, for a device's rejoin escalation and its log. */
typedef struct {
  uint32_t join_state;                /* the stack's join state, read now (for the log) */
  bool operational;                   /* that join state is OPERATIONAL */
  bool join_idle;                     /* no watchdog (re)arm for a whole window */
  uint32_t attempt;                   /* watchdog attempts since the last OPERATIONAL */
  uint32_t fires_since_advertisement; /* watchdog kicks since net_wisun_gateway_advertised() */
} net_wisun_join_status_t;

/**
 * Read the join watchdog's view. Asks the stack for its join state -- ground
 * truth, not the last event seen -- which is an IPC, so call it only when the
 * answer is needed. Application task only.
 */
void net_wisun_get_join_status(net_wisun_join_status_t *status);

/** The node's place on the Wi-SUN network, as `wisun` shows it. */
typedef struct {
  bool have_join_state;     /* the stack answered */
  const char *join_state;   /* in words: "Operational", "Configure Routing", ... */
  bool have_mac;
  uint8_t mac[8];
  bool have_global;         /* each address: the stack answered */
  uint8_t global[16];
  bool have_link_local;
  uint8_t link_local[16];
  bool have_border_router;
  uint8_t border_router[16];
  bool have_network;        /* pan_id and hop_count */
  uint16_t pan_id;
  uint8_t hop_count;
} net_wisun_info_t;

/** Read it from the stack: several IPCs, so for a console command. Application task only. */
void net_wisun_get_info(net_wisun_info_t *info);

/** No reading: what a signal level reads with no parent or no measurement
 *  (node.meshRssi's init value). */
#define NET_WISUN_RSSI_NONE  (-255)

#define NET_WISUN_MAX_NEIGHBORS  32

typedef enum {
  NET_WISUN_NEIGHBOR_PRIMARY_PARENT = 0,
  NET_WISUN_NEIGHBOR_SECONDARY_PARENT = 1,
  NET_WISUN_NEIGHBOR_CHILD = 2,
} net_wisun_neighbor_type_t;

/** One neighbor, as the stack reports it. Signal levels in dBm, or
 *  NET_WISUN_RSSI_NONE where the stack has none. */
typedef struct {
  uint8_t mac[8];
  uint8_t type;            /* net_wisun_neighbor_type_t */
  uint16_t rpl_rank;       /* 0xFFFF: unknown, or a child */
  uint16_t etx;            /* 0xFFFF: unknown */
  int16_t rsl_in_dbm;      /* the parent's signal here, smoothed (EWMA) */
  int16_t rsl_out_dbm;     /* this node's signal at the parent, smoothed */
  int16_t rssi_dbm;        /* the last packet received */
  uint32_t lifetime_s;
} net_wisun_neighbor_t;

/**
 * Read the neighbor table into @p out, up to @p max entries. Returns the
 * number written, 0 when the stack has none or cannot say. An IPC into the
 * stack for each neighbor. Application task only.
 */
size_t net_wisun_get_neighbors(net_wisun_neighbor_t *out, size_t max);

/**
 * The primary parent's signal level in dBm: the mean of its smoothed levels
 * in and out, whichever are known, else its last packet's RSSI. Returns
 * NET_WISUN_RSSI_NONE with no primary parent. Application task only.
 */
int32_t net_wisun_parent_rssi(void);

/**
 * Refuse a neighbour by MAC, or with @p mac NULL accept every neighbour again.
 * For tests, to make a mesh deeper than its radios are apart: a node that
 * denies the border router reaches it through another router. Up to 10 MACs;
 * the stack keeps the list in RAM, so a reset clears it. Returns false if the
 * stack refused. Application task only.
 */
bool net_wisun_deny_mac(const uint8_t *mac);

/** The gateway was heard advertising: restart the tally of watchdog kicks
 *  since then. Application task only. */
void net_wisun_gateway_advertised(void);

#ifdef __cplusplus
}
#endif

#endif /* NET_WISUN_H */
