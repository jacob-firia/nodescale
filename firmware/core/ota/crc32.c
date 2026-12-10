// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* CRC-32, nibble-table form (64 bytes of table, ~2 cycles/bit). Same
 * polynomial, init and final inversion as zlib, so the gateway's Python
 * zlib.crc32() over a .gbl and this over the slot agree byte for byte. */
#include "crc32.h"

uint32_t crc32_update(uint32_t crc, const void *data, size_t len)
{
  static const uint32_t table[16] = {
    0x00000000, 0x1DB71064, 0x3B6E20C8, 0x26D930AC,
    0x76DC4190, 0x6B6B51F4, 0x4DB26158, 0x5005713C,
    0xEDB88320, 0xF00F9344, 0xD6D6A3E8, 0xCB61B38C,
    0x9B64C2B0, 0x86D3D2D4, 0xA00AE278, 0xBDBDF21C,
  };
  const uint8_t *p = data;

  crc = ~crc;
  while (len--) {
    crc ^= *p++;
    crc = table[crc & 0x0F] ^ (crc >> 4);
    crc = table[crc & 0x0F] ^ (crc >> 4);
  }
  return ~crc;
}
