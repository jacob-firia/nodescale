// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* fault — a processor fault recorded, then a reset at once (TheoryOfOps.md 5.8).
 *
 * The startup file leaves HardFault and the configurable faults on its default
 * loop, which parks the chip until WDOG0 fires 65 s later, and the next boot
 * can say only WDOG0. Here each fault vector captures the fault status
 * registers (CFSR, HFSR, MMFAR, BFAR), the stacked PC, LR and xPSR, the
 * running task and whether its stack pointer had left the task's stack, into
 * a .noinit record, and resets the chip. The next boot decodes the record:
 * the log line, the reset cause's reason (reset_cause_str(), so
 * nodescale.sys.reset_cause() too), and app.faultCnt and app.fault for the gateway.
 *
 * MemManage, BusFault and UsageFault are enabled as their own vectors, so a
 * bad access names itself rather than arriving as a forced HardFault.
 */
#pragma once

/** Enable the configurable fault vectors. As early as possible: main(). */
void fault_init(void);

/** If the last reset was a recorded fault, log it, name it as the reset's
 *  reason (reset_claim_reason()) and count it in NV. AppMain, before
 *  reset_log_cause(), so the reset cause's line carries the reason. */
void fault_report(void);

/** app.faultCnt and app.fault, from NV. AppMain, after the data model's init. */
void fault_publish(void);

/** `fault`: the last fault and the count. */
void fault_cli(int argc, char *argv[]);
