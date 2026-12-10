// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* core_port's data model lock (core_port.h) on CMSIS-RTOS2: one recursive
 * mutex, created on first use. data_model_init() takes it first, from
 * AppMain, before any other task can. And the critical section and the log
 * line core_log() prints (core_port.h).
 *
 * Kept apart from efr32/core_port.c, whose random number source needs PSA
 * Crypto, which an image without a radio stack does not link. */

#include "core_port.h"
#include "app_log.h"
#include "cmsis_os2.h"
#include "sl_core.h"

static osMutexId_t s_dm_mutex;

bool core_dm_lock(uint32_t timeout_ms)
{
  if (s_dm_mutex == NULL) {
    const osMutexAttr_t attr = { .name = "data model", .attr_bits = osMutexRecursive | osMutexPrioInherit };
    s_dm_mutex = osMutexNew(&attr);
  }
  uint32_t ticks = timeout_ms == UINT32_MAX ? osWaitForever : timeout_ms * osKernelGetTickFreq() / 1000u;
  return osMutexAcquire(s_dm_mutex, ticks) == osOK;
}

void core_dm_unlock(void)
{
  (void)osMutexRelease(s_dm_mutex);
}

uint32_t core_crit_enter(void)
{
  return (uint32_t)CORE_EnterCritical();
}

void core_crit_exit(uint32_t state)
{
  CORE_ExitCritical((CORE_irqState_t)state);
}

// The core's levels are the SDK's, number for number, so the level passes
// through unchanged.
_Static_assert(CORE_LOG_CRITICAL == APP_LOG_LEVEL_CRITICAL, "core log level");
_Static_assert(CORE_LOG_ERROR == APP_LOG_LEVEL_ERROR, "core log level");
_Static_assert(CORE_LOG_WARNING == APP_LOG_LEVEL_WARNING, "core log level");
_Static_assert(CORE_LOG_INFO == APP_LOG_LEVEL_INFO, "core log level");
_Static_assert(CORE_LOG_DEBUG == APP_LOG_LEVEL_DEBUG, "core log level");

// app_log_level()'s prefix, then the line: what app_log_level(level, fmt, ...)
// prints, from a va_list.
void core_log_vprint(uint8_t level, const char *fmt, va_list ap)
{
  if (app_log_check_level(level)) {
    app_log_level(level, "");
    sl_iostream_vprintf(app_log_iostream, fmt, ap);
  }
}
