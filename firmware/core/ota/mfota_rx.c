// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* The multicast FOTA receiver's socket half (mfota_rx.h). */

#include "mfota_rx.h"

#include <stdio.h>
#include <string.h>

#include "core_port.h"
#include "features.h"
#include "fw_slot.h"
#include "fw_target.h"
#include "mfota_asm.h"
#include "node_proto.h"

static net_udp_t s_udp;
static float s_version[FW_TARGET_MAX];   /* each target's |goal| of a negative goal, else 0 */
static uint32_t s_app_tag;          /* the bundle enrollment in effect */
static uint32_t s_app_tag_wanted;   /* as the bundle manager last gave it */
static uint32_t s_adv_reopens;      /* node_proto's count when ours was opened */
static mfota_rx_status_t s_status;

static void rx_cb(net_udp_t udp, const net_addr_t *src, uint16_t src_port, const uint8_t *data, size_t len,
                  int hop_limit, void *ctx)
{
  (void)udp;
  (void)src_port;
  (void)hop_limit;
  (void)ctx;
  uint64_t now = core_uptime_ms();
  if (s_status.first_ms == 0) {
    s_status.first_ms = now;
  }
  s_status.last_ms = now;
  s_status.from = *src;
  s_status.rx_count++;
  mfota_asm_datagram(data, len, s_version, s_app_tag);
}

static inline float enrolled_version(float goal)
{
  return goal < 0.0f ? -goal : 0.0f;
}

static uint32_t adv_reopens(void)
{
  node_proto_stats_t st;
  node_proto_get_stats(&st);
  return st.adv_socket_reopens;
}

/* "<tag> <version>, " for each target, into @p buf: from @p from, or
 * "<tag> <from> -> <to>, " with @p to as well. */
static void versions_text(char *buf, size_t size, const float *from, const float *to)
{
  size_t at = 0;
  buf[0] = '\0';
  for (uint8_t i = 0; i < fw_target_count && at < size; i++) {
    int n = to != NULL ? snprintf(buf + at, size - at, "%s %.1f -> %.1f, ", fw_targets[i].tag, (double)from[i],
                                  (double)to[i])
                       : snprintf(buf + at, size - at, "%s %.1f, ", fw_targets[i].tag, (double)from[i]);
    if (n < 0) {
      break;
    }
    at += (size_t)n;
  }
}

void mfota_rx_tick(void)
{
  node_properties_t *node = features_get_node();
  float version[FW_TARGET_MAX] = { 0 };
  bool changed[FW_TARGET_MAX] = { false };
  bool any_changed = false;
  bool any_enrolled = false;
  for (uint8_t i = 0; i < fw_target_count; i++) {
    version[i] = enrolled_version(*fw_target_props(&fw_targets[i], node).goal);
    changed[i] = !fw_version_eq(version[i], s_version[i]);
    any_changed |= changed[i];
    any_enrolled |= version[i] != 0.0f;
  }

  /* Any enrollment changing (begun, moved to another version, or ended)
   * means an image in progress may no longer be wanted: start over. */
  bool app_changed = s_app_tag_wanted != s_app_tag;
  if (any_changed || app_changed) {
    char text[FW_TARGET_MAX * 32];
    versions_text(text, sizeof text, s_version, version);
    core_log(CORE_LOG_INFO, "MFOTA: enrollment %sbundle %08lX -> %08lX\n", text, (unsigned long)s_app_tag,
             (unsigned long)s_app_tag_wanted);
    mfota_asm_reset();
    memcpy(s_version, version, sizeof s_version);
    s_app_tag = s_app_tag_wanted;
    s_status.first_ms = 0;
    /* A fed target's ARMED speaks for the enrolled version, which just changed. */
    for (uint8_t i = 0; i < fw_target_count; i++) {
      if (changed[i] && version[i] > 0.0f && fw_targets[i].apply == FW_APPLY_FED) {
        fw_slot_report_staged(fw_targets[i].target, version[i]);
      }
    }
  }

  if (!any_enrolled && s_app_tag == 0) {
    if (s_udp != NULL) {
      core_log(CORE_LOG_INFO, "MFOTA: un-enrolled, closing the receiver\n");
      net_udp_close(s_udp);
      s_udp = NULL;
    }
    return;
  }

  /* The gateway protocol rebuilt the advertisement socket because inbound
   * multicast had stopped reaching it (net_port.h); ours went deaf with it. */
  if (s_udp != NULL && adv_reopens() != s_adv_reopens) {
    s_adv_reopens = adv_reopens();
    if (net_udp_reopen(s_udp) == 0) {
      s_status.reopens++;
    }
  }

  if (s_udp == NULL) {
    s_adv_reopens = adv_reopens();
    s_udp = net_udp_open(MFOTA_UDP_PORT, 0, rx_cb, NULL);
    if (s_udp != NULL) {
      char text[FW_TARGET_MAX * 16];
      versions_text(text, sizeof text, version, NULL);
      core_log(CORE_LOG_INFO, "MFOTA: enrolled (%sbundle %08lX), listening on port %u\n", text, (unsigned long)s_app_tag,
               (unsigned)MFOTA_UDP_PORT);
    }
  }
}

void mfota_rx_set_app_tag(uint32_t tag)
{
  s_app_tag_wanted = tag;
}

void mfota_rx_link_changed(net_link_state_t state, bool rejoined)
{
  if (state == NET_LINK_UP && rejoined && s_udp != NULL && net_udp_reopen(s_udp) == 0) {
    s_status.reopens++;
  }
}

void mfota_rx_get_status(mfota_rx_status_t *status)
{
  *status = s_status;
  memcpy(status->version, s_version, sizeof status->version);
  status->app_tag = s_app_tag;
  status->enrolled = s_app_tag != 0;
  for (uint8_t i = 0; i < fw_target_count; i++) {
    status->enrolled |= s_version[i] > 0.0f;
  }
  status->open = s_udp != NULL;
}
