// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The coprocessor as the core sees it (coproc_core.h).

#include "coproc_core.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "app.h"
#include "app_log.h"
#include "cli.h"
#include "data_model.h"
#include "features.h"
#include "coproc_link_client.h"
#include "nv_keys.h"
#include "nvm3_default.h"

static uint8_t s_antenna;   // the stored choice, replayed each session

// node.fwCoprocCur: the coprocessor's version, from each session's hello. Retried
// while the application holds the data model.
static void report_coproc_version(void *arg)
{
  (void)arg;
  if (!data_model_lock(0)) {
    post_event_handler_delayed(report_coproc_version, NULL, 100);
    return;
  }
  features_get_node()->fwCoprocCur = coproc_link_client_peer()->version;
  data_model_unlock();
}

static bool send_antenna(void)
{
  QCBOREncodeContext *e = coproc_link_client_request(COPROC_LINK_ANTENNA, NULL, NULL, 0);
  if (e == NULL) {
    return false;
  }
  QCBOREncode_AddInt64(e, s_antenna);
  return coproc_link_client_send() == 0;
}

static void coproc_session(bool up)
{
  if (up) {
    report_coproc_version(NULL);
    if (s_antenna != 0) {   // the coprocessor boots on port 0
      (void)send_antenna();
    }
  }
}

static void cmd_antenna(int argc, char *argv[])
{
  if (argc < 3) {
    printf("\r\nantenna: port %u stored, port %u in use at the last ping (0 the board's own, 1 the U.FL)",
           (unsigned)s_antenna, (unsigned)coproc_link_client_peer()->antenna);
    return;
  }
  if (strcmp(argv[2], "0") != 0 && strcmp(argv[2], "1") != 0) {
    printf("\r\ncoproc antenna [0 | 1]");
    return;
  }
  s_antenna = (uint8_t)atoi(argv[2]);
  Ecode_t ec = nvm3_writeData(nvm3_defaultHandle, NV_KEY_ANTENNA, &s_antenna, sizeof s_antenna);
  if (ec != ECODE_NVM3_OK) {
    printf("\r\nNVM3 write failed (0x%lx); port %u until the next reboot", (unsigned long)ec, (unsigned)s_antenna);
  }
  if (!coproc_link_client_up() || !send_antenna()) {
    printf("\r\nport %u stored; the coprocessor gets it when it next answers", (unsigned)s_antenna);
    return;
  }
  printf("\r\nantenna port %u", (unsigned)s_antenna);
}

static void cmd_coproc(int argc, char *argv[])
{
  bool reboot = argc >= 2 && strcmp(argv[1], "reboot") == 0;
  bool bootloader = argc >= 2 && strcmp(argv[1], "bootloader") == 0;
  if (argc >= 2 && strcmp(argv[1], "antenna") == 0) {
    cmd_antenna(argc, argv);
    return;
  }
  if (reboot || bootloader) {
    QCBOREncodeContext *e = coproc_link_client_request(reboot ? COPROC_LINK_REBOOT : COPROC_LINK_BOOTLOADER, NULL, NULL, 0);
    if (e == NULL) {
      printf("\r\nthe coprocessor link is busy");
      return;
    }
    (void)coproc_link_client_send();
    printf("\r\nthe coprocessor was told to %s", reboot ? "reboot" : "start its serial bootloader");
    return;
  }
  if (argc >= 2) {
    printf("\r\ncoproc [reboot | bootloader | antenna [0 | 1]]");
    return;
  }
  const coproc_link_peer_t *peer = coproc_link_client_peer();
  coproc_link_stats_t st;
  coproc_link_client_get_stats(&st);
  printf("\r\nCoproc:  %s", coproc_link_client_up() ? "answering" : "not answering");
  if (st.sessions > 0) {
    printf(", version %.1f, EUI-64 %02X:%02X:%02X:%02X:%02X:%02X:%02X:%02X, up %lu s at the last ping",
           (double)peer->version, peer->eui64[0], peer->eui64[1], peer->eui64[2], peer->eui64[3],
           peer->eui64[4], peer->eui64[5], peer->eui64[6], peer->eui64[7], (unsigned long)peer->uptime_s);
    printf("\r\nBoot:    reset cause 0x%08lx", (unsigned long)peer->reset_cause);
    if (peer->heap_size > 0) {
      printf("\r\nHeap:    total %lu, used %lu, peak used %lu, at the last ping",
             (unsigned long)peer->heap_size, (unsigned long)peer->heap_used, (unsigned long)peer->heap_peak);
      printf("\r\nAntenna: port %u", (unsigned)peer->antenna);
    }
  }
  printf("\r\nLink:    %lu sessions, %lu coprocessor starts seen, %lu timeouts, %lu events, %lu messages too large",
         (unsigned long)st.sessions, (unsigned long)st.coproc_boots, (unsigned long)st.timeouts,
         (unsigned long)st.rx_events, (unsigned long)st.tx_errors);
}

void coproc_core_init(void)
{
  uint8_t port;
  if (nvm3_readData(nvm3_defaultHandle, NV_KEY_ANTENNA, &port, sizeof port) == ECODE_NVM3_OK && port <= 1) {
    s_antenna = port;
  }
  coproc_link_client_on_session(coproc_session);
  cli_register("coproc", cmd_coproc, "coproc [reboot|bootloader|antenna]");
}
