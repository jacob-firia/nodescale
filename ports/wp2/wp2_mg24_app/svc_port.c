// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The coprocessor link's port service: the header UART, relayed (svc_port.h).

#include "svc_port.h"

#include <string.h>
#include "app_log.h"
#include "em_eusart.h"
#include "coproc_link.h"
#include "link_server.h"
#include "sl_iostream_eusart_HDR_UART_config.h"
#include "uart_frame.h"
#include "uart_hal.h"

#define PORT_UART_NAME "HDR_UART"

// A COBS frame of the largest payload and its CRC, without its delimiter.
#define FRAME_MAX  (UART_FRAME_ENCODED_MAX(COPROC_LINK_PORT_MAX) - 1)

static uart_hal_handle_t s_uart;
static bool s_open;
static uint32_t s_baud = SL_IOSTREAM_EUSART_HDR_UART_BAUDRATE;
static struct {
  uint32_t rx_frames;
  uint32_t tx_frames;
  uint32_t tx_failed;
  uint32_t rx_errors;
} s_stats;

static uint8_t s_frame[FRAME_MAX];   // COBS bytes since the last delimiter
static size_t s_frame_len;
static bool s_frame_overflow;        // the frame outgrew s_frame: drop it at its delimiter
static uint8_t s_decoded[FRAME_MAX];
static uint8_t s_tx[COPROC_LINK_PORT_MAX + UART_FRAME_CRC_SIZE];
static uint8_t s_tx_frame[UART_FRAME_ENCODED_MAX(COPROC_LINK_PORT_MAX)];

static void drain(void)
{
  uint8_t junk[64];
  size_t n;
  while (uart_hal_read(s_uart, junk, sizeof junk, &n) == UART_HAL_STATUS_OK && n > 0) {
  }
  s_frame_len = 0;
  s_frame_overflow = false;
}

static void frame_end(void)
{
  if (s_frame_overflow) {
    s_stats.rx_errors++;
  } else if (s_frame_len > 0) {
    int n = uart_frame_decode(s_frame, s_frame_len, s_decoded);
    if (n < 0) {
      s_stats.rx_errors++;
    } else {
      s_stats.rx_frames++;
      QCBOREncodeContext *e = link_event_begin(COPROC_LINK_PORT_RX);
      QCBOREncode_AddBytes(e, (UsefulBufC){ s_decoded, (size_t)n });
      link_send();
    }
  }
  s_frame_len = 0;
  s_frame_overflow = false;
}

void svc_port_poll(void)
{
  if (!s_open) {
    return;
  }
  uint8_t buf[64];
  size_t n;
  while (uart_hal_read(s_uart, buf, sizeof buf, &n) == UART_HAL_STATUS_OK && n > 0) {
    for (size_t i = 0; i < n; i++) {
      if (buf[i] == 0) {
        frame_end();
      } else if (s_frame_len < sizeof s_frame) {
        s_frame[s_frame_len++] = buf[i];
      } else {
        s_frame_overflow = true;
      }
    }
  }
}

static void handle_open(QCBORDecodeContext *args)
{
  coproc_link_args_enter(args);
  int64_t id = coproc_link_get_int(args);
  int64_t baud = coproc_link_get_int(args);
  if (!coproc_link_args_exit(args)) {
    return;
  }
  if (baud < COPROC_LINK_PORT_BAUD_MIN || baud > COPROC_LINK_PORT_BAUD_MAX || s_uart == NULL) {
    link_reply(id, s_uart == NULL ? COPROC_LINK_E_STATE : COPROC_LINK_E_ARGS);
    return;
  }
  if ((uint32_t)baud != s_baud) {
    s_baud = (uint32_t)baud;
    EUSART_BaudrateSet(SL_IOSTREAM_EUSART_HDR_UART_PERIPHERAL, 0, s_baud);
  }
  drain();   // what arrived while closed belongs to no one
  s_open = true;
  app_log_info("Port: open at %lu baud\n", (unsigned long)s_baud);
  link_reply(id, COPROC_LINK_OK);
}

static void handle_send(QCBORDecodeContext *args)
{
  coproc_link_args_enter(args);
  UsefulBufC data = coproc_link_get_bytes(args);
  if (!coproc_link_args_exit(args)) {
    return;
  }
  if (!s_open || data.len == 0 || data.len > COPROC_LINK_PORT_MAX) {
    s_stats.tx_failed++;
    return;
  }
  // Framed here, not through uart_sender, to keep the write's status: CTS
  // held off for longer than the frame's time fails it.
  memcpy(s_tx, data.ptr, data.len);
  size_t n = uart_frame_encode(s_tx, data.len, s_tx_frame);
  if (uart_hal_write(s_uart, s_tx_frame, n) == UART_HAL_STATUS_OK) {
    s_stats.tx_frames++;
  } else {
    s_stats.tx_failed++;
  }
}

void svc_port_reset_client(void)
{
  if (s_open) {
    app_log_info("Port: closed\n");
  }
  s_open = false;
}

bool svc_port_handle(const char *cmd, QCBORDecodeContext *args)
{
  if (strcmp(cmd, COPROC_LINK_PORT_SEND) == 0) {
    handle_send(args);
    return true;
  }
  if (strcmp(cmd, COPROC_LINK_PORT_OPEN) == 0) {
    handle_open(args);
    return true;
  }
  bool close = strcmp(cmd, COPROC_LINK_PORT_CLOSE) == 0;
  bool state = strcmp(cmd, COPROC_LINK_PORT_STATE) == 0;
  if (!close && !state) {
    return false;
  }
  coproc_link_args_enter(args);
  int64_t id = coproc_link_get_int(args);
  if (!coproc_link_args_exit(args)) {
    return true;
  }
  if (close) {
    svc_port_reset_client();
    link_reply(id, COPROC_LINK_OK);
    return true;
  }
  QCBOREncodeContext *e = link_reply_begin(id, COPROC_LINK_OK);
  QCBOREncode_AddBool(e, s_open);
  QCBOREncode_AddUInt64(e, s_baud);
  QCBOREncode_AddUInt64(e, s_stats.rx_frames);
  QCBOREncode_AddUInt64(e, s_stats.tx_frames);
  QCBOREncode_AddUInt64(e, s_stats.tx_failed);
  QCBOREncode_AddUInt64(e, s_stats.rx_errors);
  link_send();
  return true;
}

void svc_port_init(void)
{
  s_uart = uart_hal_init(PORT_UART_NAME, (int)s_baud);
  if (s_uart == NULL) {
    app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: Port: no header UART\n");
  }
}
