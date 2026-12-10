// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The node's one hex decoder (firmware/node/hex_decode.h), as `port call`,
// `site key` and `thread join` read their bytes: both cases, an empty string,
// an odd length, a bad digit anywhere, and the bound.

#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "hex_decode.h"

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

static void nibbles(void)
{
  CHECK(hex_nibble('0') == 0 && hex_nibble('9') == 9);
  CHECK(hex_nibble('a') == 10 && hex_nibble('f') == 15);
  CHECK(hex_nibble('A') == 10 && hex_nibble('F') == 15);
  const char *bad = "gG/:@`xX \0";
  for (const char *p = bad; *p != '\0'; p++) {
    CHECK(hex_nibble(*p) == -1);
  }
  CHECK(hex_nibble('\0') == -1);
}

static void valid(void)
{
  uint8_t out[8];
  memset(out, 0xEE, sizeof out);
  CHECK(hex_decode("00ff7Fa5", out, sizeof out) == 4);
  CHECK(out[0] == 0x00 && out[1] == 0xFF && out[2] == 0x7F && out[3] == 0xA5);
  CHECK(out[4] == 0xEE);   // nothing past the input
  CHECK(hex_decode("0123456789abcdef", out, sizeof out) == 8);
  CHECK(out[0] == 0x01 && out[7] == 0xEF);
  CHECK(hex_decode("", out, sizeof out) == 0);
}

static void refused(void)
{
  uint8_t out[4];
  CHECK(hex_decode("0", out, sizeof out) == -1);          // odd
  CHECK(hex_decode("abc", out, sizeof out) == -1);
  CHECK(hex_decode("0g", out, sizeof out) == -1);         // bad digit, low
  CHECK(hex_decode("g0", out, sizeof out) == -1);         // bad digit, high
  CHECK(hex_decode("0011zz", out, sizeof out) == -1);     // bad digit, late
  CHECK(hex_decode("00:11", out, sizeof out) == -1);      // no separators
  CHECK(hex_decode("0x11", out, sizeof out) == -1);       // no prefix
  CHECK(hex_decode("0011223344", out, sizeof out) == -1); // 5 bytes into 4
  CHECK(hex_decode("00112233", out, sizeof out) == 4);    // exactly 4
  CHECK(hex_decode("00", out, 0) == -1);
}

int main(void)
{
  nibbles();
  valid();
  refused();
  printf("test_hex_decode: %d checks passed\n", s_checks);
  return 0;
}
