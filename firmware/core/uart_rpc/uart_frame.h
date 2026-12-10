// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The UART frame, the one format every serial link here speaks: the payload,
// its CRC-16-CCITT (big-endian), the two COBS-encoded together, then a 0x00
// delimiter. uart_sender and uart_receiver frame RPC messages with it; a link
// that frames other bytes (the coprocessor's header port, the main SoC's USB
// DFU) calls it directly.
//
// Both are inline: the bootloader and every image compile them where they are
// used, with no source file of their own to add to a build.

#ifndef UART_FRAME_H
#define UART_FRAME_H

#include <stddef.h>
#include <stdint.h>
#include "cobs.h"
#include "crc16.h"

#define UART_FRAME_CRC_SIZE 2

// The most bytes uart_frame_encode() writes for a payload of @p n bytes: the
// payload and CRC, COBS's overhead byte per 254, its leading code byte, and
// the delimiter.
#define UART_FRAME_ENCODED_MAX(n) \
    ((n) + UART_FRAME_CRC_SIZE + ((n) + UART_FRAME_CRC_SIZE) / 254 + 1 + 1)

// uart_frame_decode()'s refusals.
#define UART_FRAME_E_SHORT (-1)   // too short to hold a CRC
#define UART_FRAME_E_CRC   (-2)   // the CRC does not match

/**
 * @brief Frame @p length bytes of @p payload into @p out.
 *
 * Writes the CRC into @p payload[length] and @p payload[length + 1], so the
 * payload's buffer has two bytes to spare after it.
 *
 * @param out At least UART_FRAME_ENCODED_MAX(length) bytes.
 * @return The bytes written to @p out, the delimiter included.
 */
static inline size_t uart_frame_encode(uint8_t *payload, size_t length, uint8_t *out)
{
    uint16_t crc = crc16_ccitt_calculate(payload, length);
    payload[length] = (uint8_t)(crc >> 8);
    payload[length + 1] = (uint8_t)(crc & 0xFF);
    size_t n = cobs_encode(payload, length + UART_FRAME_CRC_SIZE, out);
    out[n] = 0x00;
    return n + 1;
}

/**
 * @brief Decode one frame's @p length COBS bytes (the delimiter stripped)
 * into @p out and check its CRC.
 *
 * @param out At least @p length bytes; holds the payload, then its CRC.
 * @return The payload's length, or UART_FRAME_E_SHORT or UART_FRAME_E_CRC.
 */
static inline int uart_frame_decode(const uint8_t *frame, size_t length, uint8_t *out)
{
    size_t n = cobs_decode(frame, length, out);
    if (n < UART_FRAME_CRC_SIZE) {
        return UART_FRAME_E_SHORT;
    }
    size_t payload = n - UART_FRAME_CRC_SIZE;
    uint16_t received = (uint16_t)(((uint16_t)out[payload] << 8) | out[payload + 1]);
    if (received != crc16_ccitt_calculate(out, payload)) {
        return UART_FRAME_E_CRC;
    }
    return (int)payload;
}

#endif // UART_FRAME_H
