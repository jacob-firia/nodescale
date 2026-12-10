// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* mfota_rx — the multicast FOTA receiver's socket half, on net_port.
 *
 * Listens on UDP 2114 for the gateway's multicast firmware fragments and hands
 * each datagram to the assembler (mfota_asm.h). The endpoint exists only while
 * the node is enrolled, which is a negative goal: a target's goal property
 * (fw_target.h) at -0.3 means "receive the multicast image for 0.3" for that
 * chip, app.set at "-<app>@<version>" that bundle. A node nobody enrolls
 * opens nothing. It runs on whichever network the node
 * is on, Wi-SUN or Thread, since net_port is all it uses.
 *
 * A positive goal later, for the version that is staged, applies it without a
 * download: this chip's own image by its commit, another chip's by feeding it
 * from the slot (the image's OTA manager). The slot holds one image, so a
 * campaign enrolls one target; enrolled for several, the node takes whichever
 * image it hears, except that this chip's own image armed for its commit is
 * never erased for another one (fw_slot.h).
 *
 * The rules are in firmware/docs/MulticastUpdate.md. Application task only.
 */

#ifndef MFOTA_RX_H
#define MFOTA_RX_H

#include <stdbool.h>
#include <stdint.h>
#include "fw_target.h"
#include "net_port.h"

#ifdef __cplusplus
extern "C" {
#endif

#define MFOTA_UDP_PORT  2114   /* 2112 is the advertisement, 2113 registration */

typedef struct {
  bool     enrolled;     /* any target or a bundle */
  float    version[FW_TARGET_MAX];  /* each table entry's enrolled version, as fw_targets[]; 0 if not enrolled */
  uint32_t app_tag;      /* CRC-32 of the enrolled bundle's <app>@<version>, 0 if not enrolled */
  bool     open;         /* the endpoint is open */
  uint32_t rx_count;     /* datagrams received */
  uint32_t reopens;      /* endpoint rebuilds after the network's */
  uint64_t first_ms;     /* uptime of the first datagram since enrolling, 0 if none */
  uint64_t last_ms;      /* uptime of the latest */
  net_addr_t from;       /* the latest datagram's source */
} mfota_rx_status_t;

/**
 * Once a second: open or close the endpoint to match the signs of the
 * targets' goals, start the image in progress over when an enrollment changes, and
 * rebuild the endpoint after the gateway protocol rebuilt its advertisement
 * socket (inbound multicast had stopped reaching it).
 */
void mfota_rx_tick(void);

/* The bundle enrollment, which the image's bundle manager reads from app.set
 * (an image without the app set never calls it): the CRC-32 of the enrolled
 * "<app>@<version>", 0 for none. Takes effect at the next mfota_rx_tick(). */
void mfota_rx_set_app_tag(uint32_t tag);

/** The network's link changed (net_port.h): an endpoint is rebuilt on a
 *  rejoin, as the advertisement's is. */
void mfota_rx_link_changed(net_link_state_t state, bool rejoined);

void mfota_rx_get_status(mfota_rx_status_t *status);

#ifdef __cplusplus
}
#endif

#endif /* MFOTA_RX_H */
