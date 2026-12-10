// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// nodescale.sys.utc_s()'s arithmetic (TheoryOfOps.md 8.3): the synced UTC
// clock in whole seconds since 2026-01-01 00:00 UTC. The core's small ints
// (MICROPY_OBJ_REPR_C, a 32-bit word) hold -2**30 to 2**30 - 1, so the value
// is a small int, and reading it allocates nothing, from 1991-12-23 until
// 2060-01-10 13:37:03 UTC; past that it is a long int with the right value,
// never a wrap. modnodescale.c checks UTC_S_SMALL_MAX against the port's
// MP_SMALL_INT_MAX at compile time; core/tests/test_utc_s.c tests both ends.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define UTC_S_EPOCH_UNIX 1767225600LL          // 2026-01-01 00:00:00 UTC
#define UTC_S_SMALL_MAX ((1LL << 30) - 1)      // the core's MP_SMALL_INT_MAX
#define UTC_S_SMALL_MIN (-(1LL << 30))

// @p ms is the core's UTC in ms since 1970, 0 until synced (utc_s() is None).
static inline bool utc_s_synced(uint64_t ms)
{
  return ms != 0;
}

static inline int64_t utc_s_of_ms(uint64_t ms)
{
  return (int64_t)(ms / 1000u) - UTC_S_EPOCH_UNIX;
}

static inline bool utc_s_small(int64_t s)
{
  return s >= UTC_S_SMALL_MIN && s <= UTC_S_SMALL_MAX;
}
