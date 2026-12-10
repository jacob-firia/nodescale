// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// core_port for the host tests: one thread, so the data model's lock is free.
#include "core_port.h"

// Set by a test to stand for another task (the application's dm.batch())
// holding the lock: a try then fails, as it would on the target.
bool core_host_dm_held;

bool core_dm_lock(uint32_t timeout_ms)
{
  (void)timeout_ms;
  return !core_host_dm_held;
}

void core_dm_unlock(void)
{
}

// The clock, which a test may set; 0 from the start.
uint64_t core_host_uptime_ms;

uint64_t core_uptime_ms(void)
{
  return core_host_uptime_ms;
}
