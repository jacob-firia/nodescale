// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* Wi-SUN RF test: a check of the node's sub-GHz radio against another node.
 *
 * Sends and receives test frames on the node's production PHY through the
 * Wi-SUN stack's own radio, with the SDK's RF test plugin, and counts what
 * arrives and at what RSSI. The node leaves the mesh for it and stays off
 * until a reboot: the plugin refuses while the stack is joined or joining.
 * The console's `rf` command drives it (net_wisun_mesh.c), as `ot diag` drives the
 * coprocessor's 2.4 GHz check.
 */

#ifndef NET_WISUN_RF_H
#define NET_WISUN_RF_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
  NET_WISUN_RF_OFF = 0,  /* on the mesh as usual */
  NET_WISUN_RF_LEAVING,  /* waiting for the stack to disconnect */
  NET_WISUN_RF_IDLE,     /* off the mesh, radio idle */
  NET_WISUN_RF_RX,       /* receiving test frames */
  NET_WISUN_RF_TX,       /* sending test frames */
  NET_WISUN_RF_FAILED,   /* the stack refused; `status` says why */
} net_wisun_rf_mode_t;

typedef struct {
  net_wisun_rf_mode_t mode;
  uint32_t status;       /* the last SDK status (sl_status_t), 0 when fine */
  uint16_t channel;      /* channel number within the PHY's plan */
  int8_t tx_dbm;
  uint32_t rx_frames;    /* since the last net_wisun_rf_rx() */
  int8_t rssi_first;     /* dBm; meaningful when rx_frames > 0 */
  int8_t rssi_last;
  int8_t rssi_min;
  int8_t rssi_max;
  int32_t rssi_sum;      /* for the mean */
  uint16_t tx_asked;     /* frames the last net_wisun_rf_send() asked for */
  uint16_t tx_sent;      /* of them, sent so far */
  uint32_t tx_failed;    /* RAIL TX failures (underflow, channel busy) */
} net_wisun_rf_stats_t;

/**
 * Leave the mesh until a reboot and receive on @p channel once the stack has
 * disconnected (net_wisun_rf_stats() reads LEAVING until then). Calling it
 * again changes the channel and starts a fresh receive. Application task only.
 */
void net_wisun_rf_start(uint16_t channel);

/** Clear the counts and receive on the current channel. Returns the SDK
 *  status (0 is fine). Application task only. */
uint32_t net_wisun_rf_rx(void);

/** Send @p count frames of @p len bytes, @p interval_ms apart, on the current
 *  channel; stops a receive first. Returns the SDK status (SL_STATUS_BUSY, 4,
 *  while a send runs). Application task only. */
uint32_t net_wisun_rf_send(uint16_t count, uint16_t len, uint32_t interval_ms);

/** Stop a receive; the node stays off the mesh. A send runs to its end
 *  (count x interval); start, receive and send answer busy until then. */
void net_wisun_rf_stop(void);

/** Transmit power for the frames that follow, in dBm (default 0). */
void net_wisun_rf_power(int8_t dbm);

void net_wisun_rf_stats(net_wisun_rf_stats_t *stats);

#ifdef __cplusplus
}
#endif

#endif /* NET_WISUN_RF_H */
