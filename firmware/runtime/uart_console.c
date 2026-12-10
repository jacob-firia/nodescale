// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// A console on a UART iostream: the stream for output, a receive task for input.

#include "uart_console.h"
#include "cmsis_os2.h"
#include "sl_iostream_handles.h"
#include "sl_iostream_uart.h"
#include <assert.h>

// One read's worth. The iostream's own receive buffer (its config's
// RX_BUFFER_SIZE) holds what arrives while the sink is blocked.
#define RX_CHUNK             (64)
#define RX_TASK_STACK_BYTES  (1024)
#define RX_ERROR_PAUSE_MS    (100)

static sl_iostream_t *s_stream;
static uart_console_rx_sink_t s_rx_sink;
static uint8_t s_rx_buf[RX_CHUNK];

sl_iostream_t *uart_console_init_stream(sl_iostream_t *stream)
{
  assert(stream != NULL);
  s_stream = stream;
  sl_iostream_uart_set_read_block((sl_iostream_uart_t *)s_stream, true);
  return s_stream;
}

sl_iostream_t *uart_console_init(const char *name)
{
  return uart_console_init_stream(sl_iostream_get_handle((char *)name));
}

static void rx_task(void *arg)
{
  (void)arg;
  for (;;) {
    size_t got = 0;
    // Blocks until at least one byte has arrived.
    if (sl_iostream_read(s_stream, s_rx_buf, sizeof(s_rx_buf), &got) != SL_STATUS_OK) {
      osDelay(RX_ERROR_PAUSE_MS);   // a failure may return at once; do not spin
    } else if (got > 0) {
      s_rx_sink(s_rx_buf, got);
    }
  }
}

void uart_console_rx_start(uart_console_rx_sink_t sink, osPriority_t priority)
{
  s_rx_sink = sink;
  // The RTOS allocates the stack: FreeRTOS's CMSIS layer refuses a static
  // stack without a static control block, whose size is the kernel's own.
  const osThreadAttr_t attr = {
    .name       = "uart_rx",
    .stack_size = RX_TASK_STACK_BYTES,
    .priority   = priority,
  };
  osThreadId_t id = osThreadNew(rx_task, NULL, &attr);
  assert(id != NULL);
  (void)id;
}
