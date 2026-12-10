// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// BLE on the coprocessor, for the application (ble_core.h).

#include "ble_core.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "app.h"
#include "app_log.h"
#include "cli.h"
#include "cmsis_os2.h"
#include "coproc_link_client.h"
#include "vm.h"
#include "log_ring.h"

// How long a nodescale.ble call waits for the coprocessor.
#define VM_WAIT_MS        2000
// The bench scan: any AltBeacon, 1 s windows, half the radio's time.
#define BENCH_WINDOW_MS   1000
#define BENCH_DUTY_PCT    50
#define BENCH_DEFAULT_S   5
#define BENCH_MAX_S       60

// What the application asked for (AppMain).
static ble_scan_cfg_t s_scan;
static ble_adv_cfg_t s_adv;
static bool s_bench;               // the `ble scan` bench scan replaces the application's
static uint32_t s_bench_seq;

// A nodescale.ble call: the VM fills the request, AppMain applies it and answers.
enum { REQ_SCAN, REQ_ADV };
static struct {
  int kind;
  uint32_t seq;
  ble_scan_cfg_t scan;
  ble_adv_cfg_t adv;
} s_req;
static uint32_t s_req_seq;         // the VM's
static osSemaphoreId_t s_done;
static volatile int s_done_status;
static volatile uint32_t s_done_seq;

// The window waiting for the VM.
static osMutexId_t s_mailbox_lock;
static ble_beacon_t s_mailbox[COPROC_LINK_MAX_BEACONS];
static size_t s_mailbox_count;
static bool s_mailbox_full;
static ble_core_stats_t s_stats;

// A received window, decoded (AppMain).
static ble_beacon_t s_window[COPROC_LINK_MAX_BEACONS];

// ------------------------------------------------------ to the coprocessor

static void send_scan(const ble_scan_cfg_t *cfg, coproc_link_reply_cb_t cb, void *ctx)
{
  QCBOREncodeContext *e = coproc_link_client_request(COPROC_LINK_BLE_SCAN, cb, ctx, 0);
  if (e == NULL) {
    if (cb != NULL) {
      cb(COPROC_LINK_E_NO_SPACE, NULL, ctx);
    }
    return;
  }
  QCBOREncode_AddBool(e, cfg->enable);
  QCBOREncode_AddUInt64(e, cfg->window_ms);
  QCBOREncode_AddInt64(e, cfg->mfg_id);
  QCBOREncode_AddBytes(e, (UsefulBufC){ cfg->prefix, cfg->prefix_len });
  QCBOREncode_AddUInt64(e, cfg->duty_pct);
  (void)coproc_link_client_send();
}

static void send_adv(const ble_adv_cfg_t *cfg, coproc_link_reply_cb_t cb, void *ctx)
{
  QCBOREncodeContext *e = coproc_link_client_request(cfg->enable ? COPROC_LINK_BLE_ADV : COPROC_LINK_BLE_ADV_STOP, cb, ctx, 0);
  if (e == NULL) {
    if (cb != NULL) {
      cb(COPROC_LINK_E_NO_SPACE, NULL, ctx);
    }
    return;
  }
  if (cfg->enable) {
    QCBOREncode_AddBytes(e, (UsefulBufC){ cfg->id, COPROC_LINK_BEACON_ID_LEN });
    QCBOREncode_AddInt64(e, cfg->ref_rssi);
    QCBOREncode_AddUInt64(e, cfg->mfg_rsvd);
    QCBOREncode_AddUInt64(e, cfg->mfg_id);
    QCBOREncode_AddUInt64(e, cfg->interval_ms);
    QCBOREncode_AddInt64(e, cfg->tx_dbm);
  }
  (void)coproc_link_client_send();
}

static void log_failure(int64_t status, QCBORDecodeContext *r, void *ctx)
{
  (void)r;
  if (status != COPROC_LINK_OK) {
    core_log(APP_LOG_LEVEL_ERROR, "ERROR: BLE: the coprocessor refused %s (%d)\n", (const char *)ctx, (int)status);
  }
}

static ble_scan_cfg_t s_bench_cfg = {
  .enable = true, .window_ms = BENCH_WINDOW_MS, .mfg_id = -1, .prefix_len = 0, .duty_pct = BENCH_DUTY_PCT,
};

static const ble_scan_cfg_t *bench_cfg(void)
{
  return &s_bench_cfg;
}

// A new session: the coprocessor has forgotten; tell it again.
static void on_session(bool up)
{
  if (!up) {
    return;
  }
  if (s_bench) {
    send_scan(bench_cfg(), log_failure, "the bench scan");
  } else if (s_scan.enable) {
    send_scan(&s_scan, log_failure, "the application's scan");
  }
  if (s_adv.enable) {
    send_adv(&s_adv, log_failure, "the application's advertisement");
  }
}

// ------------------------------------------------------- the VM's requests

static void vm_done(int status, uint32_t seq)
{
  s_done_status = status;
  s_done_seq = seq;
  (void)osSemaphoreRelease(s_done);
}

static void req_reply(int64_t status, QCBORDecodeContext *r, void *ctx)
{
  (void)r;
  vm_done((int)status, (uint32_t)(uintptr_t)ctx);
}

static void apply_req(void *arg)
{
  (void)arg;
  uint32_t seq = s_req.seq;
  bool up = coproc_link_client_up();
  if (s_req.kind == REQ_SCAN) {
    s_scan = s_req.scan;
    if (up && !s_bench) {
      send_scan(&s_scan, req_reply, (void *)(uintptr_t)seq);
      return;
    }
  } else {
    s_adv = s_req.adv;
    if (up) {
      send_adv(&s_adv, req_reply, (void *)(uintptr_t)seq);
      return;
    }
  }
  vm_done(COPROC_LINK_OK, seq);   // held for the next session, or for the bench scan's end
}

static int vm_request(void)
{
  uint32_t seq = s_req.seq;
  if (!post_event_handler(apply_req, NULL)) {
    return COPROC_LINK_E_NO_SPACE;
  }
  uint32_t until = osKernelGetTickCount() + VM_WAIT_MS * osKernelGetTickFreq() / 1000U;
  for (;;) {
    int32_t left = (int32_t)(until - osKernelGetTickCount());
    if (left <= 0 || osSemaphoreAcquire(s_done, (uint32_t)left) != osOK) {
      return COPROC_LINK_E_TIMEOUT;
    }
    if (s_done_seq == seq) {
      return s_done_status;
    }
    // an earlier call's late answer: keep waiting for ours
  }
}

int ble_core_set_scan(const ble_scan_cfg_t *cfg)
{
  s_req.kind = REQ_SCAN;
  s_req.scan = *cfg;
  s_req.seq = ++s_req_seq;
  return vm_request();
}

int ble_core_set_adv(const ble_adv_cfg_t *cfg)
{
  s_req.kind = REQ_ADV;
  s_req.adv = *cfg;
  s_req.seq = ++s_req_seq;
  return vm_request();
}

static void release(void *arg)
{
  (void)arg;
  bool scanning = s_scan.enable;
  bool advertising = s_adv.enable;
  s_scan.enable = false;
  s_adv.enable = false;
  (void)osMutexAcquire(s_mailbox_lock, osWaitForever);
  s_mailbox_full = false;
  (void)osMutexRelease(s_mailbox_lock);
  if (!coproc_link_client_up()) {
    return;
  }
  if (scanning && !s_bench) {
    send_scan(&s_scan, log_failure, "stopping the scan");
  }
  if (advertising) {
    send_adv(&s_adv, log_failure, "stopping the advertisement");
  }
}

void ble_core_release(void)
{
  (void)post_event_handler(release, NULL);
}

// ------------------------------------------------------------- receiving

size_t ble_core_take_window(ble_beacon_t *out, size_t max, bool *had)
{
  (void)osMutexAcquire(s_mailbox_lock, osWaitForever);
  *had = s_mailbox_full;
  size_t n = 0;
  if (s_mailbox_full) {
    n = s_mailbox_count < max ? s_mailbox_count : max;
    memcpy(out, s_mailbox, n * sizeof out[0]);
    s_mailbox_full = false;
    s_stats.windows++;
  }
  (void)osMutexRelease(s_mailbox_lock);
  return n;
}

void ble_core_get_stats(ble_core_stats_t *out)
{
  (void)osMutexAcquire(s_mailbox_lock, osWaitForever);
  *out = s_stats;
  (void)osMutexRelease(s_mailbox_lock);
}

static void print_window(size_t n, uint32_t overflow)
{
  app_log_info("BLE: %u beacon%s%s\n", (unsigned)n, n == 1 ? "" : "s", overflow ? " (more than the window holds)" : "");
  for (size_t i = 0; i < n; i++) {
    const ble_beacon_t *b = &s_window[i];
    char id[2 * COPROC_LINK_BEACON_ID_LEN + 1];
    for (size_t k = 0; k < COPROC_LINK_BEACON_ID_LEN; k++) {
      snprintf(&id[2 * k], 3, "%02x", b->id[k]);
    }
    app_log_info("  %s  x%u  %d/%d dBm  ref %d  mfg 0x%04x  %02X:%02X:%02X:%02X:%02X:%02X\n", id,
                 (unsigned)b->count, b->rssi_last, b->rssi_max, b->ref_rssi, b->mfg_id, b->addr[5],
                 b->addr[4], b->addr[3], b->addr[2], b->addr[1], b->addr[0]);
  }
}

static void on_beacons(QCBORDecodeContext *args)
{
  uint32_t overflow = (uint32_t)coproc_link_get_int(args);
  QCBORItem list;
  QCBORDecode_EnterArray(args, &list);
  size_t n = 0;
  for (uint16_t i = 0; QCBORDecode_GetError(args) == QCBOR_SUCCESS && i < list.val.uCount; i++) {
    ble_beacon_t b;
    memset(&b, 0, sizeof b);
    QCBORDecode_EnterArray(args, NULL);
    UsefulBufC id = coproc_link_get_bytes(args);
    b.count = (uint16_t)coproc_link_get_int(args);
    b.rssi_last = (int8_t)coproc_link_get_int(args);
    b.rssi_max = (int8_t)coproc_link_get_int(args);
    b.ref_rssi = (int8_t)coproc_link_get_int(args);
    b.mfg_rsvd = (uint8_t)coproc_link_get_int(args);
    b.mfg_id = (uint16_t)coproc_link_get_int(args);
    UsefulBufC addr = coproc_link_get_bytes(args);
    QCBORDecode_ExitArray(args);
    if (QCBORDecode_GetError(args) != QCBOR_SUCCESS || id.len != COPROC_LINK_BEACON_ID_LEN || addr.len != 6) {
      break;
    }
    memcpy(b.id, id.ptr, sizeof b.id);
    memcpy(b.addr, addr.ptr, sizeof b.addr);
    if (n < COPROC_LINK_MAX_BEACONS) {
      s_window[n++] = b;
    }
  }
  QCBORDecode_ExitArray(args);
  if (QCBORDecode_GetError(args) != QCBOR_SUCCESS) {
    core_log(APP_LOG_LEVEL_WARNING, "BLE: malformed beacons event\n");
    return;
  }
  if (s_bench) {
    print_window(n, overflow);
    return;
  }
  if (!s_scan.enable) {
    return;   // a window in flight as the application stopped
  }
  (void)osMutexAcquire(s_mailbox_lock, osWaitForever);
  if (s_mailbox_full) {
    s_stats.dropped++;
  }
  memcpy(s_mailbox, s_window, n * sizeof s_window[0]);
  s_mailbox_count = n;
  s_mailbox_full = true;
  s_stats.overflow += overflow;
  (void)osMutexRelease(s_mailbox_lock);
  vm_post_beacons();
}

// ---------------------------------------------------------------- `ble`

// @p ctx: the cli_defer() number it answers.
static void state_reply(int64_t status, QCBORDecodeContext *r, void *ctx)
{
  char text[160];
  if (status == COPROC_LINK_OK) {
    bool scanning = coproc_link_get_bool(r);
    bool advertising = coproc_link_get_bool(r);
    uint32_t windows = (uint32_t)coproc_link_get_int(r);
    uint32_t reports = (uint32_t)coproc_link_get_int(r);
    uint32_t matched = (uint32_t)coproc_link_get_int(r);
    uint32_t overflow = (uint32_t)coproc_link_get_int(r);
    snprintf(text, sizeof text,
             "Coproc: %s, %s; %lu windows sent, %lu reports heard, %lu AltBeacons matched, %lu overflowed",
             scanning ? "scanning" : "not scanning", advertising ? "advertising" : "not advertising",
             (unsigned long)windows, (unsigned long)reports, (unsigned long)matched, (unsigned long)overflow);
  } else {
    snprintf(text, sizeof text, "Coproc: no answer (%d)", (int)status);
  }
  cli_reply((uint32_t)(uintptr_t)ctx, text);
}

static void bench_end(void *arg)
{
  if ((uint32_t)(uintptr_t)arg != s_bench_seq || !s_bench) {
    return;
  }
  s_bench = false;
  app_log_info("BLE: bench scan over\n");
  if (coproc_link_client_up()) {
    send_scan(&s_scan, log_failure, "the application's scan");   // its own, or off
  }
}

static void cmd_ble(int argc, char *argv[])
{
  if (argc >= 2 && strcmp(argv[1], "scan") == 0) {
    int seconds = argc >= 3 ? atoi(argv[2]) : BENCH_DEFAULT_S;
    int duty = argc >= 4 ? atoi(argv[3]) : BENCH_DUTY_PCT;
    if (seconds < 1 || seconds > BENCH_MAX_S || duty < 1 || duty > 100) {
      printf("\r\nble scan [1 to %d s [1 to 100 %% duty]]", BENCH_MAX_S);
      return;
    }
    if (!coproc_link_client_up()) {
      printf("\r\nthe coprocessor is not answering");
      return;
    }
    s_bench_cfg.duty_pct = (uint8_t)duty;
    s_bench = true;
    s_bench_seq++;
    send_scan(bench_cfg(), log_failure, "the bench scan");
    post_event_handler_delayed(bench_end, (void *)(uintptr_t)s_bench_seq, (uint32_t)seconds * 1000U);
    printf("\r\nscanning %d s at %d%% duty for AltBeacons; they are logged each second%s", seconds, duty,
           s_scan.enable ? " (the application's scan resumes after)" : "");
    return;
  }
  if (argc >= 2) {
    printf("\r\nble [scan [seconds [duty %%]]]");
    return;
  }
  ble_core_stats_t st;
  ble_core_get_stats(&st);
  printf("\r\nScan:   ");
  if (s_scan.enable) {
    printf("%lu ms windows, %u%% duty, mfg ", (unsigned long)s_scan.window_ms, s_scan.duty_pct);
    if (s_scan.mfg_id < 0) {
      printf("any");
    } else {
      printf("0x%04lx", (unsigned long)s_scan.mfg_id);
    }
    printf(", ID prefix %u bytes", s_scan.prefix_len);
  } else {
    printf("off");
  }
  printf("%s", s_bench ? " (a bench scan is running)" : "");
  printf("\r\nAdvert: ");
  if (s_adv.enable) {
    printf("every %u ms at %d dBm, mfg 0x%04x, ref %d dBm", s_adv.interval_ms, s_adv.tx_dbm, s_adv.mfg_id,
           s_adv.ref_rssi);
  } else {
    printf("off");
  }
  printf("\r\nWindows: %lu to the application, %lu dropped (it was slow), %lu beacons overflowed",
         (unsigned long)st.windows, (unsigned long)st.dropped, (unsigned long)st.overflow);
  if (!coproc_link_client_up()) {
    printf("\r\nCoproc: not answering");
    return;
  }
  uint32_t seq = cli_defer(COPROC_LINK_CLIENT_TIMEOUT_MS + 500);
  if (coproc_link_client_request(COPROC_LINK_BLE_STATE, state_reply, (void *)(uintptr_t)seq, 0) == NULL) {
    cli_reply(seq, "Coproc: the link is busy");
    return;
  }
  (void)coproc_link_client_send();
}

void ble_core_init(void)
{
  s_done = osSemaphoreNew(1, 0, NULL);
  s_mailbox_lock = osMutexNew(NULL);
  coproc_link_client_on_event(COPROC_LINK_BEACONS, on_beacons);
  coproc_link_client_on_session(on_session);
  cli_register("ble", cmd_ble, "ble [scan [s [duty]]]");
}
