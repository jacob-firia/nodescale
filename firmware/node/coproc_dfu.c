// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* The coprocessor's firmware update from the slot (coproc_dfu.h). */

#include "coproc_dfu.h"

#include <string.h>

#include "app.h"
#include "app_log.h"
#include "features.h"
#include "coproc_link_client.h"
#include "fw_slot_owner.h"
#include "fw_target.h"
#include "uart_rpc/uart_rpc.h"
#include "uart_rpc/uart_sender.h"
#include "log_ring.h"

/* The oldest wp2_mg24_boot_app this image speaks to (versions are negative,
 * and fall as they rise): the one that runs at the link's rate and takes
 * chunks of CHUNK_MAX. */
#define MIN_BOOTLOADER_VER    (-102)

#define CHUNK_MAX         1024    /* bytes per dfu_chunk: the bootloader's frame is 1100 */
#define ASK_TIMEOUT_MS    1000    /* the application's reply to `bootloader` */
#define SWITCH_DELAY_MS   300     /* the coprocessor resets 50 ms after its reply */
#define PROBE_EVERY_MS    250
#define PROBE_FOR_MS      8000    /* the bootloader stays 5 s after its last frame */
#define INIT_TIMEOUT_MS   3000
#define CHUNK_TIMEOUT_MS  2000
#define CHECK_TIMEOUT_MS  5000
#define REBOOT_DELAY_MS   100     /* the bootloader's delay before it resets */

typedef enum {
  ST_IDLE,
  ST_ASK,       /* `bootloader` sent to the coprocessor application */
  ST_SWITCH,    /* waiting for the coprocessor to reset into its bootloader */
  ST_PROBE,     /* get, until the bootloader answers */
  ST_INIT,
  ST_CHUNK,
  ST_CHECK,
  ST_REBOOT,
} step_t;

static const char *const s_step_names[] = {
  [ST_IDLE] = "idle", [ST_ASK] = "asking the coprocessor", [ST_SWITCH] = "switching to the bootloader",
  [ST_PROBE] = "probing the bootloader", [ST_INIT] = "dfu_init", [ST_CHUNK] = "sending",
  [ST_CHECK] = "dfu_check", [ST_REBOOT] = "rebooting the coprocessor",
};

static uart_hal_handle_t s_uart;
static uart_rpc_context_t *s_rpc;
static coproc_dfu_done_fn s_done;

static struct {
  step_t step;
  step_t ended_at;
  int64_t id;            /* the request a ret must echo */
  bool waiting;          /* a ret for id is due by deadline_ms */
  uint64_t deadline_ms;
  uint64_t next_ms;      /* the next probe, or the end of the switch delay */
  uint64_t probe_until_ms;
  uint64_t started_ms;
  uint32_t elapsed_ms;
  uint32_t size;
  uint32_t sent;
  uint32_t chunk_len;    /* the chunk in flight */
  int64_t version;       /* the bootloader's, negative */
  uint64_t chunk_sent_ms; /* when the chunk in flight went */
  uint32_t chunks;
  uint64_t rtt_sum_ms;   /* each chunk's send to its reply */
  uint32_t rtt_max_ms;
  uint32_t attempts;
  coproc_dfu_result_t last;
} s;

static uint8_t s_chunk[CHUNK_MAX];
static uint8_t s_enc[CHUNK_MAX + 64 + 2];   /* +2: the sender appends the CRC */

const char *coproc_dfu_result_name(coproc_dfu_result_t result)
{
  switch (result) {
    case COPROC_DFU_OK:      return "ok";
    case COPROC_DFU_NO_LINK: return "the bootloader never answered";
    case COPROC_DFU_TIMEOUT: return "a reply was lost";
    case COPROC_DFU_REFUSED: return "refused by the bootloader";
    default:             return "the staged image could not be read";
  }
}

// Whatever the coprocessor application sent before it reset is noise to the
// bootloader's protocol.
static void drain(void)
{
  uint8_t junk[64];
  size_t n;
  while (uart_hal_read(s_uart, junk, sizeof junk, &n) == UART_HAL_STATUS_OK && n > 0) {
  }
}

static void finish(coproc_dfu_result_t result)
{
  s.ended_at = s.step;
  s.step = ST_IDLE;
  s.waiting = false;
  s.last = result;
  s.elapsed_ms = (uint32_t)(get_system_time_ms() - s.started_ms);
  if (coproc_link_client_suspended()) {
    coproc_link_client_resume();
  }
  (void)fw_slot_lease(false);
  if (result == COPROC_DFU_OK) {
    app_log_info("Coprocessor DFU: %lu bytes in %lu ms, %lu chunks, each answered in %lu ms on average, %lu at most; "
                 "the coprocessor is starting the new image\n", (unsigned long)s.sent, (unsigned long)s.elapsed_ms,
                 (unsigned long)s.chunks, (unsigned long)(s.chunks ? s.rtt_sum_ms / s.chunks : 0),
                 (unsigned long)s.rtt_max_ms);
  } else {
    core_log(APP_LOG_LEVEL_WARNING, "Coprocessor DFU: ended at %s after %lu of %lu bytes: %s\n",
                  s_step_names[s.ended_at], (unsigned long)s.sent, (unsigned long)s.size,
                  coproc_dfu_result_name(result));
  }
  coproc_dfu_done_fn done = s_done;
  s_done = NULL;
  if (done != NULL) {
    done(result);
  }
}

static void expect(uint32_t timeout_ms)
{
  s.waiting = true;
  s.deadline_ms = get_system_time_ms() + timeout_ms;
}

static void send_int(const char *command, int64_t arg)
{
  int64_t args[2] = { ++s.id, arg };
  (void)uart_rpc_send_command_int_args(s_rpc, command, args, strcmp(command, "reboot") == 0 ? 2 : 1);
}

// The next piece of the image, as ["dfu_chunk", [id, offset, bytes]]: the
// generic sender takes integers only.
static void send_chunk(void)
{
  uint32_t n = s.size - s.sent;
  if (n > CHUNK_MAX) {
    n = CHUNK_MAX;
  }
  if (!fw_slot_read_at(s.sent, s_chunk, n)) {
    fw_slot_forget_staged();
    finish(COPROC_DFU_SLOT);
    return;
  }
  QCBOREncodeContext e;
  QCBOREncode_Init(&e, (UsefulBuf){ s_enc, sizeof s_enc - 2 });
  QCBOREncode_OpenArray(&e);
  QCBOREncode_AddSZString(&e, "dfu_chunk");
  QCBOREncode_OpenArray(&e);
  QCBOREncode_AddInt64(&e, ++s.id);
  QCBOREncode_AddInt64(&e, (int64_t)s.sent);
  QCBOREncode_AddBytes(&e, (UsefulBufC){ s_chunk, n });
  QCBOREncode_CloseArray(&e);
  QCBOREncode_CloseArray(&e);
  UsefulBufC payload;
  if (QCBOREncode_Finish(&e, &payload) != QCBOR_SUCCESS) {
    finish(COPROC_DFU_SLOT);
    return;
  }
  s.chunk_len = n;
  s.chunk_sent_ms = get_system_time_ms();
  uart_send_packet(s_uart, (uint8_t *)payload.ptr, payload.len);
  expect(CHUNK_TIMEOUT_MS);
}

// The bootloader's only message: ret(id, status) for dfu_* and reboot,
// ret(id, version, button, led) for get, the version negative.
static void rx(const char *command, QCBORDecodeContext *args)
{
  int64_t v[4] = { 0 };
  size_t n = 0;
  if (strcmp(command, "ret") != 0 || uart_rpc_decode_int_args(args, v, 4, &n) != 0 || n < 2 ||
      !s.waiting || v[0] != s.id) {
    return;   // noise from the rate change, or a reply after its timeout
  }
  s.waiting = false;
  switch (s.step) {
    case ST_PROBE:
      if (v[1] >= 0) {
        s.waiting = true;   // not the bootloader: keep probing
        return;
      }
      s.version = v[1];
      if (v[1] > MIN_BOOTLOADER_VER) {
        // Its frames are too small for CHUNK_MAX. The image stays staged:
        // the bootloader is what must change, by SWD.
        core_log(APP_LOG_LEVEL_WARNING, "Coprocessor DFU: the bootloader is version %ld; this image needs %d or later\n",
                 (long)v[1], MIN_BOOTLOADER_VER);
        finish(COPROC_DFU_REFUSED);
        return;
      }
      app_log_info("Coprocessor DFU: the bootloader answered (version %ld); sending %lu bytes in chunks of %u\n",
                   (long)v[1], (unsigned long)s.size, (unsigned)CHUNK_MAX);
      s.step = ST_INIT;
      send_int("dfu_init", 0);
      expect(INIT_TIMEOUT_MS);
      break;
    case ST_INIT:
      if (v[1] != 1) {
        finish(COPROC_DFU_REFUSED);
        return;
      }
      s.step = ST_CHUNK;
      send_chunk();
      break;
    case ST_CHUNK:
      if (v[1] != 1) {
        // Most often a bootloader that reset and lost its parser: the next
        // attempt starts over from dfu_init.
        finish(COPROC_DFU_REFUSED);
        return;
      }
      s.sent += s.chunk_len;
      {
        uint32_t rtt = (uint32_t)(get_system_time_ms() - s.chunk_sent_ms);
        s.chunks++;
        s.rtt_sum_ms += rtt;
        s.rtt_max_ms = rtt > s.rtt_max_ms ? rtt : s.rtt_max_ms;
      }
      {
        int32_t pct = (int32_t)((uint64_t)s.sent * 100U / s.size);
        *fw_target_props(fw_target_applied(FW_APPLY_FED), features_get_node()).pct = pct > 99 ? 99 : (pct < 1 ? 1 : pct);
      }
      if (s.sent < s.size) {
        send_chunk();
      } else {
        s.step = ST_CHECK;
        send_int("dfu_check", 0);
        expect(CHECK_TIMEOUT_MS);
      }
      break;
    case ST_CHECK:
      if (v[1] != 1) {
        // The bootloader parsed the whole image and will not boot it: those
        // bytes will not do, and the next campaign stages them again.
        core_log(APP_LOG_LEVEL_WARNING, "Coprocessor DFU: the bootloader rejected the staged image; record cleared\n");
        fw_slot_forget_staged();
        finish(COPROC_DFU_REFUSED);
        return;
      }
      s.step = ST_REBOOT;
      send_int("reboot", REBOOT_DELAY_MS);
      expect(1000);
      break;
    case ST_REBOOT:
      finish(COPROC_DFU_OK);
      break;
    default:
      break;
  }
}

void coproc_dfu_init(uart_hal_handle_t uart)
{
  s_uart = uart;
}

static void ask_reply(int64_t status, QCBORDecodeContext *results, void *ctx)
{
  (void)results;
  (void)ctx;
  if (s.step != ST_ASK) {
    return;
  }
  // Whatever the answer, the bootloader is next: a coprocessor that did not reply
  // may be in it already. The switch happens in the poll, outside the link
  // client's own receive loop.
  if (status != COPROC_LINK_OK) {
    core_log(APP_LOG_LEVEL_WARNING, "Coprocessor DFU: `bootloader` answered %ld; probing anyway\n", (long)status);
  }
  s.step = ST_SWITCH;
  s.next_ms = get_system_time_ms() + SWITCH_DELAY_MS;
}

bool coproc_dfu_start(coproc_dfu_done_fn done)
{
  uint32_t size = fw_slot_coproc_staged_size();
  if (s.step != ST_IDLE || s_uart == NULL || size == 0 || !fw_slot_lease(true)) {
    return false;
  }
  if (s_rpc == NULL) {
    s_rpc = uart_rpc_init(s_uart, rx);
    if (s_rpc == NULL) {
      (void)fw_slot_lease(false);
      return false;
    }
  }
  uint32_t attempts = s.attempts;
  memset(&s, 0, sizeof s);
  s.attempts = attempts + 1;
  s_done = done;
  s.size = size;
  s.started_ms = get_system_time_ms();
  app_log_info("Coprocessor DFU: the staged image v%.1f, %lu bytes\n", (double)fw_slot_coproc_staged_version(),
               (unsigned long)size);
  QCBOREncodeContext *e = coproc_link_client_request(COPROC_LINK_BOOTLOADER, ask_reply, NULL, ASK_TIMEOUT_MS);
  if (e != NULL && coproc_link_client_send() == 0) {
    s.step = ST_ASK;
  } else {
    // No session: the coprocessor may be sitting in its bootloader already.
    s.step = ST_SWITCH;
    s.next_ms = get_system_time_ms();
  }
  return true;
}

bool coproc_dfu_active(void)
{
  return s.step != ST_IDLE;
}

void coproc_dfu_poll(void)
{
  if (s.step == ST_IDLE || s.step == ST_ASK) {
    return;
  }
  uint64_t now = get_system_time_ms();
  if (s.step == ST_SWITCH) {
    if (now < s.next_ms) {
      return;
    }
    coproc_link_client_suspend();
    drain();
    s.step = ST_PROBE;
    s.next_ms = now;
    s.probe_until_ms = now + PROBE_FOR_MS;
  }
  uart_rpc_rx_poll(s_rpc);
  if (s.step == ST_PROBE) {
    if (now >= s.probe_until_ms) {
      finish(COPROC_DFU_NO_LINK);
    } else if (now >= s.next_ms) {
      // At the link's rate. The lone delimiter first ends whatever partial
      // frame the bootloader's buffer holds.
      s.next_ms = now + PROBE_EVERY_MS;
      static const uint8_t delimiter = 0;
      (void)uart_hal_write(s_uart, &delimiter, 1);
      send_int("get", 0);
      s.waiting = true;
      s.deadline_ms = s.probe_until_ms;
    }
    return;
  }
  if (s.waiting && now >= s.deadline_ms) {
    // The reboot's reply can be lost to the reset itself; dfu_check has passed.
    finish(s.step == ST_REBOOT ? COPROC_DFU_OK : COPROC_DFU_TIMEOUT);
  }
}

void coproc_dfu_get_status(coproc_dfu_status_t *out)
{
  out->active = s.step != ST_IDLE;
  out->step = s_step_names[out->active ? s.step : s.ended_at];
  out->sent = s.sent;
  out->size = s.size;
  out->elapsed_ms = out->active ? (uint32_t)(get_system_time_ms() - s.started_ms) : s.elapsed_ms;
  out->attempts = s.attempts;
  out->last = s.last;
}
