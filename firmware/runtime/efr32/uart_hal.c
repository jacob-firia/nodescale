// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* uart_hal on an EFR32 image: core/uart_rpc's UART over an SDK iostream (the
 * coprocessor link). Part of the NodeScale runtime. On the coprocessor it also carries the header UART (svc_port.c). */

#include "uart_hal.h"
#include "sl_iostream.h"
#include "sli_iostream.h"
#include "sl_iostream_handles.h"
#include "sl_iostream_uart.h"
#include "sl_sleeptimer.h"
#include "cmsis_os2.h"
#include "app_log.h"

/* Transmit by DMA where the instance is in the iostream's async TX mode
 * (SL_IOSTREAM_<type>_<name>_ASYNC_TX, defined in the image's CMakeLists.txt):
 * the writer blocks on a semaphore while the LDMA feeds the UART, and the CPU
 * goes to other tasks. The coprocessor's AppMain runs above OpenThread's stack task,
 * so the polled write, a byte at a time, held OpenThread off for the whole
 * frame: 12 ms for a 1144-byte datagram at 921600. The DMA channel is the one
 * the iostream already holds for TX, so the LDMA budget is unchanged. Elsewhere
 * the SDK refuses the async write and this falls back to the polled one.
 *
 * A write returns once the DMA has handed its last byte to the UART, with up
 * to two bytes still shifting out, which is fine for a link that is never
 * reconfigured. The main SoC's link is not in the iostream's async TX mode, so it
 * stays on the polled write, which returns at TXC.
 *
 * One write at a time per UART: uart_sender's frame buffer is a single
 * static. Each UART keeps its own write in flight, so one whose peer holds CTS
 * off (the coprocessor's header UART with nothing on it) never stalls another. */

/* The UARTs an image opens: the coprocessor link, and on the coprocessor its header UART. */
#define UART_HAL_MAX 2

typedef struct {
    sl_iostream_t *stream;
    sli_iostream_write_async_op_t tx_op;
    osSemaphoreId_t tx_done;
    volatile bool tx_busy;
    uint32_t rx_dst;              /* the RX DMA's DST when last seen */
    uint32_t rx_moved;            /* sleeptimer ticks then */
    uint32_t rx_deferred_since;   /* the first read that waited */
    bool rx_deferring;
} hal_uart_t;

static hal_uart_t s_uarts[UART_HAL_MAX];

static void tx_done(sli_iostream_write_async_op_t *op, sl_status_t status, void *arg)
{
    (void)op;
    (void)status;
    hal_uart_t *u = arg;
    u->tx_busy = false;
    (void)osSemaphoreRelease(u->tx_done);   /* from the LDMA interrupt */
}

/* Waits for the write in flight. False if it did not finish in time. */
static bool tx_wait(hal_uart_t *u, uint32_t timeout_ms)
{
    if (osKernelGetState() != osKernelRunning) {
        uint32_t start = uart_hal_ms();
        while (u->tx_busy && uart_hal_ms() - start < timeout_ms) {
        }
    } else {
        while (u->tx_busy && osSemaphoreAcquire(u->tx_done, timeout_ms) == osOK) {
        }
    }
    return !u->tx_busy;
}

/* Reading between frames. The SDK's iostream read pauses the RX DMA to check
 * and move its ring (sl_iostream_uart.c, rx_buffer_empty and
 * update_ring_buffer), and nothing is masked meanwhile: the read takes an RTOS
 * mutex. A reader preempted in that window leaves the UART undrained, and at
 * 921600 baud the coprocessor's USART0 (two bytes) overruns after 22 us, the main SoC's
 * EUSART1 (a 16-byte FIFO) after 174 us. USBD and the Wi-SUN tasks run above
 * the main SoC's AppMain, and its EUSART1 IF.RXOF was set after `ot help` replies
 * were lost.
 *
 * So a read goes to the SDK only once something has arrived and the RX DMA's
 * write pointer has stood still for RX_QUIET_MS, which a frame never does
 * (each side sends a frame's bytes back to back), or once reading has waited
 * RX_DEFER_MAX_MS, well inside the 2 KB ring's 22 ms of the line. Idle, a poll
 * never pauses the DMA. Each UART keeps its own watch. */
#define RX_QUIET_MS      1
#define RX_DEFER_MAX_MS 10

static bool rx_readable(hal_uart_t *u)
{
    const sl_iostream_uart_context_t *ctx = (const sl_iostream_uart_context_t *)u->stream->context;
    if (ctx->rx_empty) {
        return false;
    }
    uint32_t dst = LDMA_PERIPH->CH[ctx->rx_dma.channel].DST;
    uint32_t now = sl_sleeptimer_get_tick_count();
    if (dst != u->rx_dst) {
        u->rx_dst = dst;
        u->rx_moved = now;
    }
    if (now - u->rx_moved >= sl_sleeptimer_ms_to_tick(RX_QUIET_MS)) {
        u->rx_deferring = false;
        return true;
    }
    if (!u->rx_deferring) {
        u->rx_deferring = true;
        u->rx_deferred_since = now;
    }
    if (now - u->rx_deferred_since >= sl_sleeptimer_ms_to_tick(RX_DEFER_MAX_MS)) {
        u->rx_deferring = false;
        return true;
    }
    return false;
}

uart_hal_handle_t uart_hal_init(char *device, int baudrate) {

    // Look up the iostream by device name; the rate is its iostream config's
    sl_iostream_t *iostream = sl_iostream_get_handle(device);
    (void)baudrate;
    if (iostream == NULL) {
        return NULL;
    }

    hal_uart_t *u = NULL;
    for (size_t i = 0; i < UART_HAL_MAX && u == NULL; i++) {
        if (s_uarts[i].stream == iostream || s_uarts[i].stream == NULL) {
            u = &s_uarts[i];
        }
    }
    if (u == NULL) {
        uart_hal_log_err("UART: more UARTs than UART_HAL_MAX");
        return NULL;
    }

    sl_iostream_uart_set_read_block((sl_iostream_uart_t*)iostream, false);

    u->stream = iostream;
    if (u->tx_done == NULL) {
        u->tx_done = osSemaphoreNew(1, 0, NULL);
    }

    return (uart_hal_handle_t)u;
}

uart_hal_status_t uart_hal_read(uart_hal_handle_t handle, uint8_t *buffer, size_t buffer_size, size_t *bytes_read) {
    if (buffer == NULL || bytes_read == NULL) {
        return UART_HAL_STATUS_ERROR;
    }

    hal_uart_t *u = handle;
    if (!rx_readable(u)) {
        *bytes_read = 0;
        return UART_HAL_STATUS_NO_DATA;
    }

    sl_status_t status = sl_iostream_read(u->stream, buffer, buffer_size, bytes_read);

    switch (status) {
        case SL_STATUS_OK:
            return UART_HAL_STATUS_OK;
        case SL_STATUS_EMPTY:
        case SL_STATUS_WOULD_BLOCK:
            *bytes_read = 0;
            return UART_HAL_STATUS_NO_DATA;
        default:
            *bytes_read = 0;
            return UART_HAL_STATUS_ERROR;
    }
}

uart_hal_status_t uart_hal_write(uart_hal_handle_t handle, const uint8_t *buffer, size_t length) {
    if (buffer == NULL || length == 0) {
        return UART_HAL_STATUS_ERROR;
    }

    hal_uart_t *u = handle;
    if (u->tx_done != NULL) {
        /* The frame's time at 115200, the slowest rate either side runs,
         * plus a margin: a DMA that has not finished by then never will. */
        uint32_t timeout_ms = 50U + (uint32_t)(length / 8U);
        if (!tx_wait(u, timeout_ms)) {
            uart_hal_log_err("UART TX: the last DMA write never finished; frame dropped");
            return UART_HAL_STATUS_TIMEOUT;
        }
        (void)osSemaphoreAcquire(u->tx_done, 0);   /* a release left by a late finish */
        u->tx_busy = true;
        if (sli_iostream_init_async_write_op(&u->tx_op, (void *)buffer, length, tx_done, u) == SL_STATUS_OK
            && sli_iostream_async_write(u->stream, &u->tx_op) == SL_STATUS_OK) {
            if (!tx_wait(u, timeout_ms)) {
                uart_hal_log_err("UART TX: DMA write timed out");
                return UART_HAL_STATUS_TIMEOUT;
            }
            return UART_HAL_STATUS_OK;
        }
        u->tx_busy = false;   /* not in async TX mode: the polled write below */
    }

    sl_status_t status = sl_iostream_write(u->stream, buffer, length);

    return (status == SL_STATUS_OK) ? UART_HAL_STATUS_OK : UART_HAL_STATUS_ERROR;
}

uart_hal_status_t uart_hal_deinit(uart_hal_handle_t handle) {
    // No specific deinitialization needed for sl_iostream
    (void)handle;
    return UART_HAL_STATUS_OK;
}

uint32_t uart_hal_ms(void)
{
    uint64_t ticks = sl_sleeptimer_get_tick_count64();
    uint32_t freq  = sl_sleeptimer_get_timer_frequency();
    return (uint32_t)(ticks * 1000 / freq);
}

void uart_hal_log_err(const char *msg)
{
    app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: %s\n", msg);
}
