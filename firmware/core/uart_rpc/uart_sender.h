// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Sender for UART-based RPC using COBS framing and CRC checking.
// This module handles adding CRC, COBS encoding, and sending messages over UART.

#ifndef UART_SENDER_H
#define UART_SENDER_H

#include <stdint.h>
#include <stddef.h>
#include "uart_hal.h"

/**
 * @brief Sends a data packet over UART.
 *
 * This function orchestrates the sending process:
 * 1. Calculates a CRC-16-CCITT over the payload.
 * 2. Appends the CRC to the payload.
 * 3. Encodes the combined payload+CRC with COBS.
 * 4. Appends the zero-byte frame delimiter.
 * 5. Transmits the final frame over UART.
 *
 * @param payload Pointer to the data payload to send.
 * @param length The length of the payload in bytes.
 */
void uart_send_packet(uart_hal_handle_t uart_handle, uint8_t *payload, size_t length);

#endif // UART_SENDER_H
