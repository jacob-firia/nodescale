// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// MicroPython HAL for the core on the main SoC: time, console I/O and the VM's waits.
#ifndef NODESCALE_MPHALPORT_H
#define NODESCALE_MPHALPORT_H

#include <stdint.h>
#include "py/mpconfig.h"
#include "py/obj.h"

// Atomic sections mask interrupts. Callers keep them short; the scheduler and
// GC use them around a few loads and stores.
static inline uint32_t mp_hal_disable_irq(void)
{
  uint32_t state;
  __asm volatile ("mrs %0, primask\n cpsid i" : "=r" (state) :: "memory");
  return state;
}

static inline void mp_hal_enable_irq(uint32_t state)
{
  __asm volatile ("msr primask, %0" :: "r" (state) : "memory");
}

#define MICROPY_BEGIN_ATOMIC_SECTION()     mp_hal_disable_irq()
#define MICROPY_END_ATOMIC_SECTION(state)  mp_hal_enable_irq(state)

// The VM's event hook (vm.c): bumps the heartbeat and drains the core's queue.
void vm_event_hook(void);
#define MICROPY_INTERNAL_EVENT_HOOK        vm_event_hook()

// Block the VM task until something for it arrives, or the timeout ends.
void mp_hal_wfe(int timeout_ms);
#define MICROPY_INTERNAL_WFE(TIMEOUT_MS)   mp_hal_wfe(TIMEOUT_MS)

// pyexec brackets every execution with these (vm.c): the core interrupts
// Python only while it executes.
void vm_exec_begin(void);
void vm_exec_end(void);
#define MICROPY_BOARD_BEFORE_PYTHON_EXEC(input_kind, exec_flags) vm_exec_begin()
#define MICROPY_BOARD_AFTER_PYTHON_EXEC(input_kind, exec_flags, ret_val, ret) vm_exec_end()

void mp_hal_set_interrupt_char(int c);
void mp_hal_port_init(void);

// While @p buf is set, the VM's output goes into it (@p size bytes, kept
// NUL-terminated, carriage returns dropped) instead of the console: a `py`
// statement's reply (5.9). NULL gives the console back. The VM task only.
void mp_hal_stdout_capture(char *buf, size_t size);

// A busy wait on the microsecond timer, for bit-banged buses (onewire).
void mp_hal_delay_us_fast(mp_uint_t us);

// onewire's bit slots (60 to 70 us) run with interrupts masked. The radio
// already tolerates far longer: a flash page erase (NVM3, LittleFS) stalls
// the CPU for milliseconds.
#define mp_hal_quiet_timing_enter()        mp_hal_disable_irq()
#define mp_hal_quiet_timing_exit(irq_state) mp_hal_enable_irq(irq_state)

// The pins of machine.Pin (machine_pin.c), as the extmod bit-banged buses
// (SoftI2C, onewire, time_pulse_us) use them. Only the pins board.py names
// can be had.
typedef struct _machine_pin_obj_t {
  mp_obj_base_t base;
  qstr name;      // "PC05"
  uint8_t port;   // GPIO_Port_TypeDef
  uint8_t pin;
  uint8_t index;  // in machine_pin.c's table
} machine_pin_obj_t;
typedef const machine_pin_obj_t *mp_hal_pin_obj_t;
// A macro too: py/mphal.h substitutes its generic "virtual pin" API unless
// mp_hal_pin_obj_t is defined.
#define mp_hal_pin_obj_t mp_hal_pin_obj_t
#define MP_HAL_PIN_FMT "%q"

mp_hal_pin_obj_t mp_hal_get_pin_obj(mp_obj_t pin_in);
#define mp_hal_pin_name(p)                 ((p)->name)
void mp_hal_pin_open_drain(mp_hal_pin_obj_t pin);
void mp_hal_pin_od_low(mp_hal_pin_obj_t pin);
void mp_hal_pin_od_high(mp_hal_pin_obj_t pin);
int mp_hal_pin_read(mp_hal_pin_obj_t pin);

#endif
