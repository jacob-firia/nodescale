// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Hex text to bytes, for the console commands that take bytes as hex digits
// (`port call`, `site key`, `thread join`) and the parsers of addresses
// written in hex. Upper or lower case, no prefix, no separators.
// core/tests/test_hex_decode.c tests it.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// One hex digit's value, or -1 if @p c is not one.
static inline int hex_nibble(char c)
{
  if (c >= '0' && c <= '9') {
    return c - '0';
  }
  if (c >= 'a' && c <= 'f') {
    return c - 'a' + 10;
  }
  if (c >= 'A' && c <= 'F') {
    return c - 'A' + 10;
  }
  return -1;
}

// Decode @p hex, two digits a byte, into @p out, which holds @p max bytes.
// Returns the number of bytes written (0 for an empty string), or -1 for an
// odd number of digits, a character that is not a hex digit, or more than
// @p max bytes. On -1, @p out may hold part of the input.
static inline int hex_decode(const char *hex, uint8_t *out, size_t max)
{
  size_t n = strlen(hex);
  if (n % 2 != 0 || n / 2 > max) {
    return -1;
  }
  for (size_t i = 0; i < n / 2; i++) {
    int hi = hex_nibble(hex[2 * i]);
    int lo = hex_nibble(hex[2 * i + 1]);
    if (hi < 0 || lo < 0) {
      return -1;
    }
    out[i] = (uint8_t)(hi << 4 | lo);
  }
  return (int)(n / 2);
}
