// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// nodescale.nv's refusal line (firmware/node/nv_refused.h): a flood,
// 33,074 refusals in two minutes, gets two lines, and their counts add up
// to every refusal; a refusal after a quiet minute gets a line at once.

#include <assert.h>
#include <stdio.h>

#include "nv_refused.h"

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

int main(void)
{
  nv_refused_t r = {0};
  uint32_t unlogged = 99;
  // The first refusal, whenever it comes, has its line.
  CHECK(nv_refused_log(&r, 5000, &unlogged) && unlogged == 0);

  // The flood: a refusal every 3.6 ms for two minutes.
  int lines = 1;
  uint32_t counted = 1;   // the first line's own
  uint64_t t = 5000;
  for (int i = 1; i < 33074; i++) {
    t = 5000 + (uint64_t)i * 36u / 10u;
    if (nv_refused_log(&r, t, &unlogged)) {
      lines++;
      counted += unlogged + 1u;   // those before it, and its own
    }
  }
  CHECK(lines == 2);
  CHECK(counted + r.unlogged == 33074);
  printf("test_nv_refused: 33,074 refusals in two minutes: %d lines, every refusal counted\n", lines);

  // Quiet for a minute: the next refusal has its line, with the count the
  // flood left unlogged.
  uint32_t left = r.unlogged;
  CHECK(nv_refused_log(&r, t + NV_REFUSED_LOG_MS, &unlogged) && unlogged == left);
  CHECK(!nv_refused_log(&r, t + NV_REFUSED_LOG_MS + 1, &unlogged));
  printf("test_nv_refused: after a quiet minute, a line at once carrying the %lu left over; %d checks passed\n",
         (unsigned long)left, s_checks);
  return 0;
}
