// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* reset.h — why the chip last reset, and the watchdog that resets it.
 *
 * The mechanism, the same on every image: the EMU reset cause latched at
 * boot, a software-reset reason carried across the reset in .noinit, and
 * WDOG0. The policy stays with the image: when to feed, how long the period
 * is (it depends on the image's WDOG0 clock branch), and how a software reset
 * is sequenced (the main SoC's sys_mon_reboot()).
 */

#ifndef RESET_H
#define RESET_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "em_wdog.h"
#include "sl_status.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Longest software-reset reason kept across the reset, terminator included. */
#define RESET_REASON_LEN 128

/**
 * @brief Latch and clear the EMU reset cause
 *
 * EMU_RSTCAUSE accumulates causes until something clears it, so this must run
 * before any other code can look at or clear it: call it from the image's
 * app_init_pre_clock(), the first hook sl_main_init() runs. main() is too late:
 * sl_main_init() has run every component's early init by then, and
 * OpenThread's crash handler reads and clears the register there. It touches
 * only the always-clocked EMU, so it is safe that early.
 */
void reset_capture_cause(void);

/**
 * @brief Raw EMU_RSTCAUSE bits latched at boot
 * @return Bitmask of EMU_RSTCAUSE_* values (EMU_RSTCAUSE_WDOG0 etc.)
 */
uint32_t reset_cause(void);

/**
 * @brief Log the reset cause once at boot, and claim a software reset's reason
 *
 * If the last reset is one reset_mark_software() named, its reason is kept for
 * reset_cause_str(). A power-on leaves the .noinit marker scrambled, so an
 * unrecognised marker means "no software reset since power-on". A marker
 * pending without a SYSREQ cause means something else reset the chip first (a
 * watchdog during the countdown), and the reason is not claimed. A watchdog or
 * lockup reset logs at WARNING; everything else at INFO.
 * @note Call once, after logging is up.
 */
void reset_log_cause(void);

/**
 * @brief Name the latched reset cause, e.g. "WDOG0", "POR|PIN" or
 *        "SYSREQ (rebootTmo from gateway)"
 *
 * A SYSREQ that reset_mark_software() named carries its reason in parentheses.
 * Writes "none" when nothing is latched.
 *
 * @param buf  Destination, always null-terminated
 * @param size Size of buf
 */
void reset_cause_str(char *buf, size_t size);

/**
 * @brief Record @p reason for the boot after the software reset about to happen
 * @param reason One line naming the cause; truncated to RESET_REASON_LEN - 1.
 *               NULL records "unspecified".
 * @return Software resets since power-on, this one included
 * @note Marks only. The caller resets the chip; reset_reboot() does both.
 */
uint32_t reset_mark_software(const char *reason);

/**
 * @brief Name the last reset after the fact: a SYSREQ whose marker could not
 *        survive it
 *
 * The Gecko bootloader installing an image (an OTA commit) decompresses in the
 * RAM the marker lives in, so the boot after it finds none. The image knows
 * the cause from its own record (fw_slot.c: the staged image is the one now
 * running) and claims it here, for reset_cause_str() and the log. Does nothing
 * when the reset was not a SYSREQ or already has a reason.
 * @param reason One line naming the cause.
 * @return true if claimed
 */
bool reset_claim_reason(const char *reason);

/**
 * @brief Make the board safe for a reset the image is about to make on purpose
 *
 * reset_reboot() calls it first; a reset that goes another way (the
 * bootloader's install of an OTA commit) calls it itself. Weak, and nothing by
 * default: an image with actuators parks them here and waits for them to come
 * to rest (the node core's safe_out_park()). May block the calling task.
 * @param reason The reset's reason, as reset_reboot() takes it.
 */
void reset_prepare(const char *reason);

/**
 * @brief reset_prepare(), mark @p reason (reset_mark_software()), give the log
 *        100 ms to reach its host, and reset the chip
 * @note Blocks the calling task for those 100 ms, and for whatever
 *       reset_prepare() waits.
 */
__attribute__((noreturn)) void reset_reboot(const char *reason);

/**
 * @brief The software-reset reason as marked, for the caller's log line
 */
const char *reset_marked_reason(void);

/**
 * @brief Arm the MCU hardware watchdog (WDOG0)
 *
 * Counts in EM1 (the default would stall it whenever the core idles, the very
 * case it is there to catch); frozen while halted under a debugger; unlocked,
 * so a wedged bench session can still be dug out. The period in time is
 * @p period cycles of the image's WDOG0CLK branch (sl_clock_manager_tree_config.h).
 *
 * @param period WDOG0 period select
 * @return SL_STATUS_OK, or the status of the failed bus-clock enable (the
 *         watchdog is then not armed)
 */
sl_status_t reset_wdog_start(WDOG_PeriodSel_TypeDef period);

/** @brief Feed WDOG0. A no-op until reset_wdog_start() has run. */
void reset_wdog_feed(void);

#ifdef __cplusplus
}
#endif

#endif /* RESET_H */
