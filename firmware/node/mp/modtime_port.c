// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The port's part of the time module (extmod/modtime.c includes this file
// through MICROPY_PY_TIME_INCLUDEFILE): time.time(), gmtime(), localtime().
//
// The wall clock is the gateway's, UTC since 1970, synced from its
// advertisements (net_core_utc_ms(), core/utc_sync.h); localtime() is UTC too.
// Until it is synced, time.time() counts from boot, so a value under a billion
// says the clock is not set; nodescale.sys.utc() says it directly.

#include "shared/timeutils/timeutils.h"

static mp_obj_t mp_time_time_get(void)
{
  return timeutils_obj_from_timestamp((mp_timestamp_t)(mp_hal_time_ns() / 1000000000ULL));
}

static void mp_time_localtime_get(timeutils_struct_time_t *tm)
{
  timeutils_seconds_since_epoch_to_struct_time((mp_timestamp_t)(mp_hal_time_ns() / 1000000000ULL), tm);
}
