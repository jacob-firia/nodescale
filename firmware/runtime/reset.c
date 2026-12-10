// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* reset — the EMU reset cause, the software-reset marker and WDOG0.
 * See reset.h. */

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "reset.h"
#include "app_log.h"
#include "sl_component_catalog.h"
#if defined(SL_CATALOG_KERNEL_PRESENT)
#include "cmsis_os2.h"
#else
#include "sl_sleeptimer.h"
#endif
#include "em_device.h"
#include "sl_clock_manager.h"
#include "sl_hal_emu.h"

// EMU_RSTCAUSE latched by reset_capture_cause() before SDK init.
static uint32_t s_reset_cause = 0;

// The causes this chip can report. The main SoC has three IOVDD domains; the
// coprocessor has one.
static const struct { uint32_t mask; const char *name; } s_rstcause_bits[] = {
    { EMU_RSTCAUSE_POR,       "POR"       },
    { EMU_RSTCAUSE_PIN,       "PIN"       },
    { EMU_RSTCAUSE_EM4,       "EM4"       },
    { EMU_RSTCAUSE_WDOG0,     "WDOG0"     },
    { EMU_RSTCAUSE_WDOG1,     "WDOG1"     },
    { EMU_RSTCAUSE_LOCKUP,    "LOCKUP"    },
    { EMU_RSTCAUSE_SYSREQ,    "SYSREQ"    },
    { EMU_RSTCAUSE_DVDDBOD,   "DVDDBOD"   },
    { EMU_RSTCAUSE_DVDDLEBOD, "DVDDLEBOD" },
    { EMU_RSTCAUSE_DECBOD,    "DECBOD"    },
    { EMU_RSTCAUSE_AVDDBOD,   "AVDDBOD"   },
    { EMU_RSTCAUSE_IOVDD0BOD, "IOVDD0BOD" },
#if defined(EMU_RSTCAUSE_IOVDD1BOD)
    { EMU_RSTCAUSE_IOVDD1BOD, "IOVDD1BOD" },
#endif
    { EMU_RSTCAUSE_SETAMPER,  "SETAMPER"  },
#if defined(EMU_RSTCAUSE_IOVDD2BOD)
    { EMU_RSTCAUSE_IOVDD2BOD, "IOVDD2BOD" },
#endif
    { EMU_RSTCAUSE_VREGIN,    "VREGIN"    },
};

// Software-reset marker. Lives in .noinit so it survives the NVIC_SystemReset
// it names — SRAM is retained across a SYSREQ reset and only a power-on
// scrambles it, which the magic word detects. `pending` is set by
// reset_mark_software and consumed by the boot that follows; `count` runs
// across every software reset since power-on so a node looping on one is
// legible from a single capture.
#define SOFT_RESET_MAGIC 0x53525354U  // "SRST"
typedef struct {
    uint32_t magic;
    uint32_t count;                       // software resets since power-on
    char     reason[RESET_REASON_LEN];
    bool     pending;                     // the reset this names has not booted yet
} soft_reset_marker_t;
static soft_reset_marker_t s_soft_reset __attribute__((section(".noinit")));

// This boot's software-reset reason, "" if the last reset was not one of ours.
static char s_soft_reset_reason[RESET_REASON_LEN] = "";

static void soft_reset_marker_consume(void);

void reset_capture_cause(void)
{
    s_reset_cause = sl_hal_emu_get_reset_cause();
    // Clear it, or the next boot reports this cause plus its own.
    sl_hal_emu_clear_reset_cause();
}

uint32_t reset_cause(void)
{
    return s_reset_cause;
}

void reset_log_cause(void)
{
    char names[192];

    soft_reset_marker_consume();
    reset_cause_str(names, sizeof(names));

    bool fault = (s_reset_cause & (EMU_RSTCAUSE_WDOG0 | EMU_RSTCAUSE_WDOG1
                                   | EMU_RSTCAUSE_LOCKUP)) != 0;
    // Two calls, not a ?: level: app_log_level is a macro that tests its level.
    if (fault) {
        app_log_level(APP_LOG_LEVEL_WARNING, "Reset cause: 0x%08lx (%s)\n",
                      (unsigned long)s_reset_cause, names);
    } else {
        app_log_level(APP_LOG_LEVEL_INFO, "Reset cause: 0x%08lx (%s)\n",
                      (unsigned long)s_reset_cause, names);
    }
}

void reset_cause_str(char *buf, size_t size)
{
    size_t n = 0;

    if (size == 0) {
        return;
    }
    buf[0] = '\0';

    for (size_t i = 0; i < sizeof(s_rstcause_bits) / sizeof(s_rstcause_bits[0]); i++) {
        if ((s_reset_cause & s_rstcause_bits[i].mask) == 0) {
            continue;
        }
        int w = snprintf(&buf[n], size - n, "%s%s",
                         (n > 0) ? "|" : "", s_rstcause_bits[i].name);
        if (w < 0 || (size_t)w >= size - n) {
            break;
        }
        n += (size_t)w;
    }
    if (n == 0) {
        int w = snprintf(buf, size, "none");
        if (w < 0 || (size_t)w >= size) {
            return;
        }
        n = (size_t)w;
    }
    if (s_soft_reset_reason[0] != '\0') {
        snprintf(&buf[n], size - n, " (%s)", s_soft_reset_reason);
    }
}

bool reset_claim_reason(const char *reason)
{
    if (s_soft_reset_reason[0] != '\0' || (s_reset_cause & EMU_RSTCAUSE_SYSREQ) == 0 || reason == NULL) {
        return false;
    }
    snprintf(s_soft_reset_reason, sizeof(s_soft_reset_reason), "%s", reason);
    return true;
}

uint32_t reset_mark_software(const char *reason)
{
    if (s_soft_reset.magic != SOFT_RESET_MAGIC) {
        memset(&s_soft_reset, 0, sizeof(s_soft_reset));
        s_soft_reset.magic = SOFT_RESET_MAGIC;
    }
    s_soft_reset.count++;
    snprintf(s_soft_reset.reason, sizeof(s_soft_reset.reason), "%s",
             (reason != NULL) ? reason : "unspecified");
    s_soft_reset.pending = true;
    return s_soft_reset.count;
}

__attribute__((weak)) void reset_prepare(const char *reason)
{
    (void)reason;
}

void reset_reboot(const char *reason)
{
    reset_prepare(reason);
    (void)reset_mark_software(reason);
    // Time for the log to leave: the console task drains it under an RTOS,
    // the debugger reads RTT without one.
#if defined(SL_CATALOG_KERNEL_PRESENT)
    osDelay(100);
#else
    sl_sleeptimer_delay_millisecond(100);
#endif
    NVIC_SystemReset();
    for (;;) {
    }
}

const char *reset_marked_reason(void)
{
    return s_soft_reset.reason;
}

sl_status_t reset_wdog_start(WDOG_PeriodSel_TypeDef period)
{
    // em_wdog.c does not touch CLKEN, so the bus clock is ours to enable.
    // WDOG0CLK itself is routed by clock_manager, which is what turns the
    // period in cycles into a period in time.
    sl_status_t st = sl_clock_manager_enable_bus_clock(SL_BUS_CLOCK_WDOG0);
    if (st != SL_STATUS_OK) {
        return st;
    }

    WDOG_Init_TypeDef init = WDOG_INIT_DEFAULT;
    init.perSel = period;

    // Count while the core idles in EM1. The default is false, which would
    // silently stall the counter whenever the system is idle — stretching the
    // timeout by an unknown factor in exactly the everything-is-blocked case
    // this is here to catch. EM2/EM3 stay false; without the power_manager
    // component they are unreachable.
    init.em1Run = true;

    // Left at the WDOG_INIT_DEFAULT values deliberately: debugRun=false so the
    // counter freezes while halted under a debugger, lock=false so a wedged
    // bench session can still be dug out, warnSel disabled.
    WDOGn_Init(DEFAULT_WDOG, &init);
    return SL_STATUS_OK;
}

void reset_wdog_feed(void)
{
    WDOGn_Feed(DEFAULT_WDOG);
}

// At boot: if the last reset is one reset_mark_software named, keep its reason
// for the boot log and for reset_cause_str (see reset_log_cause).
static void soft_reset_marker_consume(void)
{
    if (s_soft_reset.magic != SOFT_RESET_MAGIC) {
        memset(&s_soft_reset, 0, sizeof(s_soft_reset));
        s_soft_reset.magic = SOFT_RESET_MAGIC;
        return;
    }
    if (s_soft_reset.pending && (s_reset_cause & EMU_RSTCAUSE_SYSREQ) != 0) {
        snprintf(s_soft_reset_reason, sizeof(s_soft_reset_reason), "%s", s_soft_reset.reason);
    }
    s_soft_reset.pending = false;
    if (s_soft_reset.count > 0) {
        app_log_level(APP_LOG_LEVEL_INFO, "Software resets since power-on: %lu\n",
                      (unsigned long)s_soft_reset.count);
    }
}
