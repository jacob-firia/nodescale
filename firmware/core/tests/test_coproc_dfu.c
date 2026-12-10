// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The coprocessor's update through the main SoC (firmware/node/coproc_dfu.c) against a
// scripted serial bootloader on the link's UART, with the coprocessor link client and
// the storage slot stubbed and time simulated.
//
// - A bootloader of version -102 or later takes the staged image in chunks of
//   1024 bytes, each written where the last ended, and boots it.
// - One that answers with an older version is refused: no dfu_init, a log
//   line that names both versions, the staged image kept, the slot released
//   and the link client given its UART back.
// - One that never answers at the link's rate ends the attempt as no link.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "app.h"
#include "coproc_link_client.h"
#include "fw_slot_owner.h"
#include "coproc_dfu.h"
#include "qcbor/qcbor.h"
#include "uart_rpc/uart_frame.h"
#include "uart_rpc/uart_hal.h"

bool core_log_host_seen(const char *text);

static int s_failures;

#define CHECK(cond)                                                     \
  do {                                                                  \
    if (!(cond)) {                                                      \
      printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);            \
      s_failures++;                                                     \
    }                                                                   \
  } while (0)

static uint64_t s_now_ms = 1000;

uint64_t get_system_time_ms(void)
{
  return s_now_ms;
}

// ------------------------------------------------------------- the slot

static uint8_t s_image[2500];
static bool s_staged;
static bool s_leased;
static int s_forgotten;

float fw_slot_coproc_staged_version(void)
{
  return 1.5f;
}

uint32_t fw_slot_coproc_staged_size(void)
{
  return s_staged ? sizeof s_image : 0;
}

bool fw_slot_lease(bool leased)
{
  s_leased = leased;
  return true;
}

bool fw_slot_read_at(uint32_t offset, uint8_t *buf, size_t len)
{
  if (offset + len > sizeof s_image) {
    return false;
  }
  memcpy(buf, s_image + offset, len);
  return true;
}

void fw_slot_forget_staged(void)
{
  s_forgotten++;
  s_staged = false;
}

// ---------------------------------------------------- the coprocessor link client

static bool s_suspended;
static int s_resumed;

QCBOREncodeContext *coproc_link_client_request(const char *name, coproc_link_reply_cb_t cb, void *ctx, uint32_t timeout_ms)
{
  (void)name;
  (void)cb;
  (void)ctx;
  (void)timeout_ms;
  return NULL;   // no session: the DFU goes straight to the bootloader
}

int coproc_link_client_send(void)
{
  return -1;
}

void coproc_link_client_suspend(void)
{
  s_suspended = true;
}

void coproc_link_client_resume(void)
{
  s_suspended = false;
  s_resumed++;
}

bool coproc_link_client_suspended(void)
{
  return s_suspended;
}

// ------------------------------------------------------- the bootloader

static int64_t s_version;       // what `get` answers; 0: nothing answers
static uint8_t s_tx[2048];      // a frame from the main SoC, as it arrives
static size_t s_tx_len;
static uint8_t s_rx[8192];      // the bootloader's replies, to be read
static size_t s_rx_len;
static size_t s_rx_pos;
static uint8_t s_flash[4096];   // what dfu_chunk wrote
static size_t s_flash_len;
static int s_gets, s_inits, s_chunks, s_checks, s_reboots;
static size_t s_chunk_max;

static void reply(int64_t id, const int64_t *vals, size_t n)
{
  uint8_t buf[64];
  QCBOREncodeContext e;
  QCBOREncode_Init(&e, (UsefulBuf){ buf, sizeof buf - UART_FRAME_CRC_SIZE });
  QCBOREncode_OpenArray(&e);
  QCBOREncode_AddSZString(&e, "ret");
  QCBOREncode_OpenArray(&e);
  QCBOREncode_AddInt64(&e, id);
  for (size_t i = 0; i < n; i++) {
    QCBOREncode_AddInt64(&e, vals[i]);
  }
  QCBOREncode_CloseArray(&e);
  QCBOREncode_CloseArray(&e);
  UsefulBufC out;
  if (QCBOREncode_Finish(&e, &out) != QCBOR_SUCCESS || s_rx_len + 80 > sizeof s_rx) {
    printf("FAIL: the bootloader's reply did not encode\n");
    s_failures++;
    return;
  }
  s_rx_len += uart_frame_encode(buf, out.len, s_rx + s_rx_len);
}

// One frame from the main SoC, its delimiter stripped: [command, [id]], or
// ["dfu_chunk", [id, offset, bytes]], or ["reboot", [id, delay]].
static void bootloader_frame(const uint8_t *frame, size_t len)
{
  if (len == 0) {
    return;   // the lone delimiter before a probe
  }
  uint8_t payload[2048];
  int n = uart_frame_decode(frame, len, payload);
  CHECK(n > 0);
  if (n <= 0) {
    return;
  }
  QCBORDecodeContext d;
  QCBORDecode_Init(&d, (UsefulBufC){ payload, (size_t)n }, QCBOR_DECODE_MODE_NORMAL);
  UsefulBufC command;
  int64_t id = 0, arg = 0;
  UsefulBufC bytes = { NULL, 0 };
  QCBORDecode_EnterArray(&d, NULL);
  QCBORDecode_GetTextString(&d, &command);
  QCBORDecode_EnterArray(&d, NULL);
  QCBORDecode_GetInt64(&d, &id);
  bool chunk = command.len == 9 && memcmp(command.ptr, "dfu_chunk", 9) == 0;
  if (chunk) {
    QCBORDecode_GetInt64(&d, &arg);
    QCBORDecode_GetByteString(&d, &bytes);
  } else if (command.len == 6 && memcmp(command.ptr, "reboot", 6) == 0) {
    QCBORDecode_GetInt64(&d, &arg);   // its delay
  }
  QCBORDecode_ExitArray(&d);
  QCBORDecode_ExitArray(&d);
  CHECK(QCBORDecode_Finish(&d) == QCBOR_SUCCESS);
#define IS(s) (command.len == strlen(s) && memcmp(command.ptr, s, command.len) == 0)
  if (IS("get")) {
    s_gets++;
    if (s_version != 0) {
      int64_t v[3] = { s_version, 0, 0 };
      reply(id, v, 3);
    }
  } else if (IS("dfu_init")) {
    s_inits++;
    s_flash_len = 0;
    reply(id, (int64_t[]){ 1 }, 1);
  } else if (chunk) {
    s_chunks++;
    s_chunk_max = bytes.len > s_chunk_max ? bytes.len : s_chunk_max;
    CHECK((size_t)arg == s_flash_len);   // it writes where the last chunk ended
    CHECK(s_flash_len + bytes.len <= sizeof s_flash);
    memcpy(s_flash + s_flash_len, bytes.ptr, bytes.len);
    s_flash_len += bytes.len;
    reply(id, (int64_t[]){ 1 }, 1);
  } else if (IS("dfu_check")) {
    s_checks++;
    reply(id, (int64_t[]){ 1 }, 1);
  } else if (IS("reboot")) {
    s_reboots++;
    reply(id, (int64_t[]){ 1 }, 1);
  } else {
    printf("FAIL: the bootloader got %.*s\n", (int)command.len, (const char *)command.ptr);
    s_failures++;
  }
#undef IS
}

uart_hal_handle_t uart_hal_init(char *device, int baudrate)
{
  (void)device;
  (void)baudrate;
  return s_tx;
}

uart_hal_handle_t uart_hal_init_handle(void *handle)
{
  return handle;
}

uart_hal_status_t uart_hal_read(uart_hal_handle_t handle, uint8_t *buffer, size_t buffer_size, size_t *bytes_read)
{
  (void)handle;
  size_t n = s_rx_len - s_rx_pos;
  if (n > buffer_size) {
    n = buffer_size;
  }
  memcpy(buffer, s_rx + s_rx_pos, n);
  s_rx_pos += n;
  if (s_rx_pos == s_rx_len) {
    s_rx_pos = s_rx_len = 0;
  }
  *bytes_read = n;
  return n > 0 ? UART_HAL_STATUS_OK : UART_HAL_STATUS_NO_DATA;
}

uart_hal_status_t uart_hal_write(uart_hal_handle_t handle, const uint8_t *buffer, size_t length)
{
  (void)handle;
  for (size_t i = 0; i < length; i++) {
    if (buffer[i] == 0) {
      bootloader_frame(s_tx, s_tx_len);
      s_tx_len = 0;
    } else if (s_tx_len < sizeof s_tx) {
      s_tx[s_tx_len++] = buffer[i];
    }
  }
  return UART_HAL_STATUS_OK;
}

uart_hal_status_t uart_hal_deinit(uart_hal_handle_t handle)
{
  (void)handle;
  return UART_HAL_STATUS_OK;
}

uint32_t uart_hal_ms(void)
{
  return (uint32_t)s_now_ms;
}

void uart_hal_log_err(const char *msg)
{
  (void)msg;
}

// ------------------------------------------------------------- the runs

static int s_done_calls;
static coproc_dfu_result_t s_result;

static void done(coproc_dfu_result_t result)
{
  s_done_calls++;
  s_result = result;
}

// One attempt against a bootloader that answers `get` with @p version (0:
// nothing answers), until it ends or 20 s pass.
static coproc_dfu_result_t attempt(int64_t version)
{
  s_version = version;
  s_staged = true;
  s_forgotten = s_gets = s_inits = s_chunks = s_checks = s_reboots = 0;
  s_chunk_max = s_flash_len = 0;
  s_done_calls = 0;
  CHECK(coproc_dfu_start(done));
  CHECK(s_leased);
  for (int i = 0; i < 4000 && coproc_dfu_active(); i++) {
    s_now_ms += 5;
    coproc_dfu_poll();
  }
  CHECK(!coproc_dfu_active());
  CHECK(s_done_calls == 1);
  CHECK(!s_leased);
  CHECK(!s_suspended);   // the link client has its UART back
  return s_result;
}

static void test_a_current_bootloader_takes_the_image(int64_t version)
{
  CHECK(attempt(version) == COPROC_DFU_OK);
  CHECK(s_inits == 1 && s_checks == 1 && s_reboots == 1);
  CHECK(s_chunks == 3 && s_chunk_max == 1024);
  CHECK(s_flash_len == sizeof s_image && memcmp(s_flash, s_image, sizeof s_image) == 0);
  CHECK(s_forgotten == 0);
}

static void test_an_older_bootloader_is_refused(void)
{
  CHECK(attempt(-101) == COPROC_DFU_REFUSED);
  CHECK(s_gets >= 1 && s_inits == 0 && s_chunks == 0);
  CHECK(core_log_host_seen("Coprocessor DFU: the bootloader is version -101; this image needs -102 or later"));
  CHECK(s_forgotten == 0 && s_staged);   // the image is fine; the bootloader must change
  coproc_dfu_status_t st;
  coproc_dfu_get_status(&st);
  CHECK(st.last == COPROC_DFU_REFUSED && st.sent == 0);
}

static void test_silence_is_no_link(void)
{
  uint64_t from = s_now_ms;
  CHECK(attempt(0) == COPROC_DFU_NO_LINK);
  CHECK(s_gets >= 20 && s_inits == 0);   // a probe every 250 ms
  CHECK(s_now_ms - from >= 8000);
  CHECK(s_forgotten == 0 && s_staged);
}

int main(void)
{
  for (size_t i = 0; i < sizeof s_image; i++) {
    s_image[i] = (uint8_t)(i * 7 + 3);
  }
  coproc_dfu_init(uart_hal_init("XG_UART", 921600));

  test_a_current_bootloader_takes_the_image(-102);
  test_an_older_bootloader_is_refused();
  test_silence_is_no_link();
  test_a_current_bootloader_takes_the_image(-103);

  if (s_failures) {
    printf("test_coproc_dfu: %d failure(s)\n", s_failures);
    return 1;
  }
  printf("test_coproc_dfu: all passed\n");
  return 0;
}
