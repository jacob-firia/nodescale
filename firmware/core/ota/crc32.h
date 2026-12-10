// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

#ifndef CRC32_H
#define CRC32_H

#include <stdint.h>
#include <stddef.h>

/**
 * @brief CRC-32 (IEEE 802.3, reflected, as zlib computes it).
 * @param crc  Running value; 0 to start. Feed the previous return value to
 *             continue over the next piece.
 * @param data Bytes to fold in.
 * @param len  Their count.
 * @return The CRC over everything fed so far. Matches Python's zlib.crc32().
 */
uint32_t crc32_update(uint32_t crc, const void *data, size_t len);

#endif // CRC32_H
