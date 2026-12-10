// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* ble_core — BLE on the coprocessor, for the application (TheoryOfOps.md 7.3).
 *
 * The application (nodescale.ble) asks for a scan and an advertisement; the core
 * holds what it asked, sends it over the coprocessor link and replays it whenever a
 * new link session starts (a coprocessor reset). Each scan window's beacons wait
 * in a one-window mailbox for the VM, which takes them in its event hook; a
 * window the VM has not taken when the next arrives is counted as dropped.
 * Neither scanning nor advertising is in the core: with no application,
 * nothing runs. The `ble` command shows the state and runs a short bench scan.
 *
 * ble_core_init() and the command run in AppMain; the ble_core_set_*() and
 * _release() calls are the VM task's, and wait for AppMain (5.2 rule 3).
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "coproc_link.h"

typedef struct {
  bool enable;
  uint32_t window_ms;       // the coalescing window, COPROC_LINK_BLE_WINDOW_MIN_MS to _MAX_MS
  int32_t mfg_id;           // -1: any manufacturer
  uint8_t prefix[COPROC_LINK_BEACON_ID_LEN];
  uint8_t prefix_len;       // the beacon ID's first bytes to match; 0: any
  uint8_t duty_pct;         // the radio's share spent scanning, 1 to 100
} ble_scan_cfg_t;

typedef struct {
  bool enable;
  uint8_t id[COPROC_LINK_BEACON_ID_LEN];
  int8_t ref_rssi;          // dBm at 1 m
  uint8_t mfg_rsvd;
  uint16_t mfg_id;
  uint16_t interval_ms;     // 20 to 10240
  int8_t tx_dbm;
} ble_adv_cfg_t;

// One beacon ID's reports over a window, as the coprocessor coalesced them.
typedef struct {
  uint8_t id[COPROC_LINK_BEACON_ID_LEN];
  uint8_t addr[6];          // the advertiser's BLE address, as received
  uint16_t count;
  int8_t rssi_last;
  int8_t rssi_max;
  int8_t ref_rssi;
  uint8_t mfg_rsvd;
  uint16_t mfg_id;
} ble_beacon_t;

typedef struct {
  uint32_t windows;         // windows the VM took
  uint32_t dropped;         // windows replaced before the VM took them
  uint32_t overflow;        // beacon IDs past COPROC_LINK_MAX_BEACONS in a window
} ble_core_stats_t;

// Handle the beacons event and link sessions; register `ble`. AppMain, after
// the coprocessor link has started.
void ble_core_init(void);

// The application's scan and advertisement. VM task: waits for the
// coprocessor's answer (or applies at the next session if it is not up). Returns
// COPROC_LINK_OK or a COPROC_LINK_E_* status.
int ble_core_set_scan(const ble_scan_cfg_t *cfg);
int ble_core_set_adv(const ble_adv_cfg_t *cfg);

// The VM restarts: stop the application's scan and advertisement. VM task;
// does not wait.
void ble_core_release(void);

// Take the waiting window, if any: up to @p max beacons into @p out. Returns
// how many; false in *@p had when no window was waiting. Any task (the VM's
// event hook).
size_t ble_core_take_window(ble_beacon_t *out, size_t max, bool *had);

void ble_core_get_stats(ble_core_stats_t *out);
