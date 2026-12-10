// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* UART HAL adapter for Silabs Gecko Bootloader context.
 *
 * Implements uart_hal.h using the bootloader serial driver API
 * (btl_serial_driver.h). The UART is assumed to be already initialized
 * by the bootloader startup code.
 */

#include "uart_rpc/uart_hal.h"
#include "driver/btl_serial_driver.h"

// Sentinel value returned as a handle (UART is pre-initialized)
static uint8_t *s_sentinel = (uint8_t *)0xCAFEBABE;

uart_hal_handle_t uart_hal_init(char *device, int baudrate)
{
    (void)device;
    (void)baudrate;
    return s_sentinel;
}

uart_hal_handle_t uart_hal_init_handle(void *handle)
{
    (void)handle;
    return s_sentinel;
}

uart_hal_status_t uart_hal_read(uart_hal_handle_t handle, uint8_t *buffer,
                                size_t buffer_size, size_t *bytes_read)
{
    (void)handle;

    if (buffer == NULL || bytes_read == NULL) {
        return UART_HAL_STATUS_ERROR;
    }

    size_t available = uart_getRxAvailableBytes();
    if (available == 0) {
        *bytes_read = 0;
        return UART_HAL_STATUS_NO_DATA;
    }

    size_t to_read = (available < buffer_size) ? available : buffer_size;
    size_t received = 0;
    int32_t ret = uart_receiveBuffer(buffer, to_read, &received, false, 0);

    *bytes_read = received;

    if (ret != 0) {  // BOOTLOADER_OK == 0
        return UART_HAL_STATUS_ERROR;
    }

    return UART_HAL_STATUS_OK;
}

uart_hal_status_t uart_hal_write(uart_hal_handle_t handle,
                                 const uint8_t *buffer, size_t length)
{
    (void)handle;

    int32_t ret = uart_sendBuffer(buffer, length, true);
    if (ret != 0) {
        return UART_HAL_STATUS_ERROR;
    }

    return UART_HAL_STATUS_OK;
}

uart_hal_status_t uart_hal_deinit(uart_hal_handle_t handle)
{
    (void)handle;
    return UART_HAL_STATUS_OK;
}

// The bootloader keeps no log: the transport's errors (uart_hal.h) go nowhere,
// and a release build's link drops their text.
void uart_hal_log_err(const char *msg)
{
    (void)msg;
}
