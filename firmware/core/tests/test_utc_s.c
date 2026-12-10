// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// nodescale.sys.utc_s()'s arithmetic (firmware/node/utc_s.h) at both ends: None
// before sync, 0 at 2026-01-01, negative before it, a small int on a 32-bit
// SoC until 2060-01-10 13:37:03 UTC and the right value after, never a wrap.
// modnodescale.c checks the small-int bounds against the port's at compile time.

#include <assert.h>
#include <stdio.h>

#include "utc_s.h"

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

#define MS(unix_s) ((uint64_t)(unix_s) * 1000u)

static void none_before_sync(void)
{
  CHECK(!utc_s_synced(0));
  CHECK(utc_s_synced(1));
  CHECK(utc_s_synced(MS(UTC_S_EPOCH_UNIX)));
}

static void the_2026_end(void)
{
  CHECK(UTC_S_EPOCH_UNIX == 1767225600LL);            // 2026-01-01 00:00:00 UTC
  CHECK(utc_s_of_ms(MS(UTC_S_EPOCH_UNIX)) == 0);
  CHECK(utc_s_of_ms(MS(UTC_S_EPOCH_UNIX) + 999u) == 0); // whole seconds
  CHECK(utc_s_of_ms(MS(UTC_S_EPOCH_UNIX) + 1000u) == 1);
  CHECK(utc_s_of_ms(MS(UTC_S_EPOCH_UNIX) - 1000u) == -1);
  CHECK(utc_s_of_ms(MS(1795780800LL)) == 28555200);    // 2026-11-27 12:00 UTC
  CHECK(utc_s_small(0) && utc_s_small(-1) && utc_s_small(28555200));
  // The small ints reach back to 1991-12-23 10:22:56 UTC; a clock before
  // that (1 ms past 1970) is a long int with the exact value.
  CHECK(UTC_S_EPOCH_UNIX + UTC_S_SMALL_MIN == 693483776LL);
  CHECK(utc_s_small(utc_s_of_ms(MS(693483776LL))));
  CHECK(!utc_s_small(utc_s_of_ms(MS(693483775LL))));
  CHECK(utc_s_of_ms(1) == -UTC_S_EPOCH_UNIX);
  CHECK(!utc_s_small(utc_s_of_ms(1)));
}

static void the_2060_end(void)
{
  int64_t last = UTC_S_EPOCH_UNIX + UTC_S_SMALL_MAX;
  CHECK(last == 2840967423LL);                         // 2060-01-10 13:37:03 UTC
  CHECK(UTC_S_SMALL_MAX == (1LL << 30) - 1);
  CHECK(utc_s_of_ms(MS(last)) == (1LL << 30) - 1);
  CHECK(utc_s_small(utc_s_of_ms(MS(last))));
  // One second on: a long int, counting on, not a wrap to -2**30.
  CHECK(utc_s_of_ms(MS(last + 1)) == 1LL << 30);
  CHECK(!utc_s_small(utc_s_of_ms(MS(last + 1))));
  CHECK(utc_s_of_ms(MS(last + 1)) - utc_s_of_ms(MS(last)) == 1);
  // 2200-01-01 00:00 UTC: still the exact count.
  CHECK(utc_s_of_ms(MS(7258118400LL)) == 7258118400LL - UTC_S_EPOCH_UNIX);
  // The largest UTC the core's 64-bit ms clock holds.
  CHECK(utc_s_of_ms(UINT64_MAX) == (int64_t)(UINT64_MAX / 1000u) - UTC_S_EPOCH_UNIX);
  CHECK(utc_s_of_ms(UINT64_MAX) > 0);
}

int main(void)
{
  none_before_sync();
  the_2026_end();
  the_2060_end();
  printf("test_utc_s: %d checks passed\n", s_checks);
  return 0;
}
