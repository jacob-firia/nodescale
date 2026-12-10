// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* The coprocessor link in memory: uart_hal.h (core/uart_rpc) with no UART under it.
 *
 * On a WP2 the link server (wp2_mg24_app) and its client (core/coproc_link) are
 * on two chips with a UART between them. Here both are in one image, and
 * this joins them: what one end writes, the other reads at its next poll.
 * The FG25 side's name for the link is XG_UART and the MG24's FG_UART, as on
 * the board, so neither end's code changes. Both ends read and write only in
 * AppMain, so the rings need no lock. Writes are instant, which a UART's are
 * not: the link's timing is not this image's to measure.
 */

#include <stdbool.h>
#include <string.h>

#include "uart_hal.h"
#include "app_log.h"
#include "sl_sleeptimer.h"

// Each direction holds a few whole frames (MAX_COBS_FRAME_SIZE, 1410 bytes):
// a handler can send a reply and an event before the other end polls.
#define RING_SIZE  8192u

typedef struct {
  uint8_t buf[RING_SIZE];
  size_t head;   // next write
  size_t tail;   // next read
  bool overrun_logged;
} ring_t;

typedef struct {
  const char *name;
  ring_t *rx;
  ring_t *tx;
} end_t;

static ring_t s_to_mg24;   // the FG25 side's writes, the MG24 side's reads
static ring_t s_to_fg25;
static end_t s_ends[2] = {
  { "XG_UART", &s_to_fg25, &s_to_mg24 },   // the FG25 side (coproc_link_client)
  { "FG_UART", &s_to_mg24, &s_to_fg25 },   // the MG24 side (link_server)
};

static size_t ring_used(const ring_t *r)
{
  return (r->head + RING_SIZE - r->tail) % RING_SIZE;
}

uart_hal_handle_t uart_hal_init(char *device, int baudrate)
{
  (void)baudrate;
  for (size_t i = 0; i < sizeof s_ends / sizeof s_ends[0]; i++) {
    if (strcmp(device, s_ends[i].name) == 0) {
      return &s_ends[i];
    }
  }
  app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: no in-memory link end named %s\n", device);
  return NULL;
}

uart_hal_handle_t uart_hal_init_handle(void *handle)
{
  return handle;
}

uart_hal_status_t uart_hal_read(uart_hal_handle_t handle, uint8_t *buffer, size_t buffer_size, size_t *bytes_read)
{
  if (handle == NULL || buffer == NULL || bytes_read == NULL) {
    return UART_HAL_STATUS_ERROR;
  }
  ring_t *r = ((end_t *)handle)->rx;
  size_t n = 0;
  while (n < buffer_size && r->tail != r->head) {
    buffer[n++] = r->buf[r->tail];
    r->tail = (r->tail + 1) % RING_SIZE;
  }
  *bytes_read = n;
  return n > 0 ? UART_HAL_STATUS_OK : UART_HAL_STATUS_NO_DATA;
}

// A frame that does not fit is lost whole, as an overrun would lose it on a
// UART, and the link's timeouts and pings recover from it the same way.
uart_hal_status_t uart_hal_write(uart_hal_handle_t handle, const uint8_t *buffer, size_t length)
{
  if (handle == NULL || buffer == NULL || length == 0) {
    return UART_HAL_STATUS_ERROR;
  }
  ring_t *r = ((end_t *)handle)->tx;
  if (RING_SIZE - 1 - ring_used(r) < length) {
    if (!r->overrun_logged) {
      r->overrun_logged = true;
      app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: in-memory coprocessor link full, frame dropped\n");
    }
    return UART_HAL_STATUS_ERROR;
  }
  for (size_t i = 0; i < length; i++) {
    r->buf[r->head] = buffer[i];
    r->head = (r->head + 1) % RING_SIZE;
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
  uint64_t ticks = sl_sleeptimer_get_tick_count64();
  uint32_t freq = sl_sleeptimer_get_timer_frequency();
  return (uint32_t)(ticks * 1000 / freq);
}

void uart_hal_log_err(const char *msg)
{
  app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: %s\n", msg);
}
