// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

#ifndef CRC16_H
#define CRC16_H

#include <stdint.h>
#include <stddef.h>

/**
 * @brief Calculate the CRC-16-CCITT for a block of data.
 *
 * This function computes the CRC using the polynomial 0x1021 and an initial
 * value of 0xFFFF. This is a common standard used in many serial protocols.
 * The implementation is a straightforward, non-table-driven approach to
 * minimize code size.[2, 3]
 *
 * @param data Pointer to the data buffer.
 * @param length The number of bytes in the buffer.
 * @return The calculated 16-bit CRC.
 */
uint16_t crc16_ccitt_calculate(const uint8_t *data, size_t length);

#endif // CRC16_H
