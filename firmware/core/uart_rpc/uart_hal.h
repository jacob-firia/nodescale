// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

#ifndef UART_HAL_H
#define UART_HAL_H

#include <stdint.h>
#include <stddef.h>

/**
 * @brief UART HAL return status codes
 */
typedef enum {
    UART_HAL_STATUS_OK = 0,
    UART_HAL_STATUS_ERROR,
    UART_HAL_STATUS_NO_DATA,
    UART_HAL_STATUS_TIMEOUT
} uart_hal_status_t;

typedef void *uart_hal_handle_t;

/**
 * @brief Initialize the UART HAL
 * 
 * @param device The device name (e.g., "/dev/ttyS0")
 * @param baudrate The baud rate for UART communication
 * @return A handle to the initialized UART HAL, or NULL on failure
 */
uart_hal_handle_t uart_hal_init(char *device, int baudrate);

/**
 * @brief Initialize the UART HAL with an existing handle
 * 
 * @param handle Pointer to an existing UART handle (e.g., sl_iostream_t*)
 * @return A handle to the initialized UART HAL, or NULL on failure
 */
uart_hal_handle_t uart_hal_init_handle(void *handle);

/**
 * @brief Read data from UART
 * 
 * Attempts to read up to buffer_size bytes from the UART into the provided buffer.
 * This function should be non-blocking and return immediately with the number
 * of bytes actually read.
 * 
 * @param buffer Pointer to buffer to store received data
 * @param buffer_size Maximum number of bytes to read
 * @param bytes_read Pointer to store the actual number of bytes read
 * @return UART_HAL_STATUS_OK on success, error code otherwise
 */
uart_hal_status_t uart_hal_read(uart_hal_handle_t handle, uint8_t *buffer, size_t buffer_size, size_t *bytes_read);

/**
 * @brief Write data to UART
 * 
 * Writes the specified number of bytes from the buffer to the UART.
 * This function should block until all data is transmitted or an error occurs.
 * 
 * @param buffer Pointer to data to transmit
 * @param length Number of bytes to transmit
 * @return UART_HAL_STATUS_OK on success, error code otherwise
 */
uart_hal_status_t uart_hal_write(uart_hal_handle_t handle, const uint8_t *buffer, size_t length);

/**
 * @brief Deinitialize the UART HAL
 * 
 * Clean up any resources allocated during initialization.
 * 
 * @return UART_HAL_STATUS_OK on success, error code otherwise
 */
uart_hal_status_t uart_hal_deinit(uart_hal_handle_t handle);

/**
 * @brief Get current system time in milliseconds.
 *
 * Used by the receiver for stale-frame timeout detection.
 * Must be monotonic (need not handle wrap for practical uptimes).
 *
 * @return System uptime in milliseconds.
 */
uint32_t uart_hal_ms(void);

/**
 * @brief Log an error message from the UART RPC layer.
 *
 * Provides a portable error-logging hook so that the transport-layer code
 * (uart_receiver, uart_rpc, uart_sender) can report problems without
 * depending on a specific logging framework.  Implementation is
 * platform-specific (the port's log on the main SoC, the coprocessor's own
 * logger on the coprocessor).
 *
 * @param msg  Null-terminated error message (no trailing newline needed).
 */
void uart_hal_log_err(const char *msg);

#endif // UART_HAL_H
