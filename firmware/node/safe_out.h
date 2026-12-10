// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* safe_out: outputs the core keeps safe, and keepalives it times
 * (TheoryOfOps.md 5.12; nodescale.safe in mp/modnodescale_safe.c).
 *
 * A safe output is an application pin, driven by the core alone, with a safe
 * level and up to two bus frames (SPI or I2C) that complete the safe state
 * behind an expander, such as a disable bit in an expander's output
 * register. The core applies the safe state:
 *   - at boot, from the declaration kept in NV, before anything else runs;
 *   - at every soft restart, and when the supervisor interrupts a hung VM;
 *   - before every reset it makes on purpose, then waits the declared settle
 *     time so a mechanism comes to rest (safe_out_park());
 *   - at a processor fault, the pins only (safe_out_fault());
 *   - when a lease runs out: an output is energised only for the lease the
 *     application last gave (drive()), so a VM that stalls stops it within
 *     the lease;
 *   - at the end of a pulse, and of a ramp to 0.
 * Pulses and ramps are timed by the core's tick (TIMER2, 1 ms), PWM by TIMER3.
 *
 * A keepalive kicks an external watchdog every period (a pin toggle, or SPI
 * frames alternated) from the same tick, while the application renews it.
 *
 * The core's frames share the mikroBUS SPI and I2C with the application's own
 * machine.SPI and machine.I2C. A frame waits until the VM is between transfers
 * and every chip select the core knows of (its frames', and those the
 * application names, safe_out_set_chip_selects()) is high, so it never clocks
 * into a device the application has selected. A safe state's frame that has
 * waited SAFE_FORCE_MS for a chip select raises it and goes.
 *
 * Call safe_out_boot() from app_init() and safe_out_init() from app_start().
 * Everything else is safe from any task; nothing here may be called from an
 * interrupt but safe_out_fault().
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define SAFE_OUT_MAX        4       // safe outputs
#define SAFE_FRAMES_MAX     2       // frames per output, or per keepalive
#define SAFE_FRAME_LEN      8       // bytes in a frame
#define SAFE_KEEPALIVE_MAX  2
#define SAFE_SETTLE_MAX_MS  5000
#define SAFE_LEASE_MAX_MS   60000
#define SAFE_PERIOD_MIN_MS  2
#define SAFE_PERIOD_MAX_MS  10000
#define SAFE_RAMP_STEP_MS   10      // a ramp's duty moves this often
#define SAFE_FORCE_MS       10      // a safe state's frame waits this long for a chip select

typedef enum { SAFE_BUS_NONE = 0, SAFE_BUS_SPI = 1, SAFE_BUS_I2C = 2 } safe_bus_t;

typedef struct {
  uint8_t bus;        // safe_bus_t
  uint8_t len;        // 1 to SAFE_FRAME_LEN
  uint8_t dev;        // SPI: the chip select's application pin index (active low); I2C: the 7-bit address
  uint8_t mode;       // SPI: polarity << 1 | phase
  uint32_t rate;      // SPI: the bit rate; I2C: the bus frequency when the application has no I2C
  uint8_t data[SAFE_FRAME_LEN];
} safe_frame_t;

typedef struct {
  uint8_t pin;        // application pin index (machine_pin_by_index())
  uint8_t safe;       // the safe level, 0 or 1
  uint8_t nframes;
  uint8_t pad;
  uint32_t freq;      // PWM frequency, shared by every PWM output; 0 for a level output
  safe_frame_t frames[SAFE_FRAMES_MAX];
} safe_decl_t;

typedef enum { SAFE_STATE_SAFE, SAFE_STATE_ON, SAFE_STATE_PULSE, SAFE_STATE_RAMP } safe_state_t;

typedef struct {
  safe_state_t state;
  uint16_t duty;          // 0 when safe; a level output is 0 or 65535
  uint32_t left_ms;       // until the lease, pulse or ramp ends
  uint32_t expired;       // leases that ran out, since boot
  uint32_t frames_sent;   // safe-state frames sent, since boot
  uint32_t frames_failed; // safe-state frames a device refused or a bus lost, since boot
  bool frames_pending;    // a safe-state frame waits for the bus
} safe_status_t;

typedef struct {
  uint32_t sent;
  uint32_t late;      // kicks sent after their time, the bus busy
  uint32_t missed;    // whole periods without a kick
  bool active;        // kicking: started, renewed within the lease
  uint8_t reply_len;
  uint8_t reply[SAFE_FRAME_LEN];   // what the device answered the last frame sent
} safe_ka_status_t;

void safe_out_boot(void);
void safe_out_init(void);

// Whether a safe output, or a keepalive's pin, holds application pin @p index.
bool safe_out_holds(unsigned int index);

// Declare @p d, or replace the declaration on its pin, and put the output in
// its safe state; kept in NV when it changed. The handle, or -EINVAL (a bad
// pin, frame or frequency, another PWM frequency), -ENOSPC (four outputs, or
// three PWM ones, already).
int safe_out_declare(const safe_decl_t *d);
// Make the output on @p index safe and drop its declaration (and from NV).
void safe_out_forget(unsigned int index);
void safe_out_forget_all(void);
const safe_decl_t *safe_out_decl(int handle);

// Energise at @p duty (0 to 65535; a level output takes anything above 0 as
// on) for @p lease_ms, after which the core makes it safe unless renewed by
// another call. duty 0 makes it safe now. 0, or -EINVAL.
int safe_out_drive(int handle, uint16_t duty, uint32_t lease_ms);
// Energise at @p duty for exactly @p ms, then make it safe. 0, or -EINVAL.
int safe_out_pulse(int handle, uint16_t duty, uint32_t ms);
// Move a PWM output's duty to @p to over @p over_ms, a step every
// SAFE_RAMP_STEP_MS, energised for @p lease_ms; a ramp that ends at 0 makes
// it safe. 0, or -EINVAL (a level output, a lease shorter than the ramp).
int safe_out_ramp(int handle, uint16_t to, uint32_t over_ms, uint32_t lease_ms);
void safe_out_make_safe(int handle);
void safe_out_status(int handle, safe_status_t *out);

// Every output safe now, and every keepalive stopped: the VM's restart and the
// supervisor's interrupt of a hung VM (@p why is logged).
void safe_out_all_safe(const char *why);
// safe_out_all_safe(), its frames forced out, then the settle time: before a
// reset the core makes on purpose. Blocks the calling task.
void safe_out_park(const char *why);
// The pins only, by register: from a fault handler, about to reset.
void safe_out_fault(void);

void safe_out_set_settle_ms(uint16_t ms);
uint16_t safe_out_settle_ms(void);
// The application's other chip selects on the SPI bus (a mask of pin
// indices), which the core's frames wait for; cleared at a VM restart.
void safe_out_set_chip_selects(uint32_t mask);

// Keepalives: every @p period_ms toggle @p pin_index (< 0 for none) or send
// frames[0], frames[1], frames[0]... (nframes 1 or 2), while renewed within
// @p lease_ms. The handle, or -EINVAL, -ENOSPC.
int safe_ka_start(uint32_t period_ms, int pin_index, const safe_frame_t *frames, unsigned int nframes,
                  uint32_t lease_ms);
int safe_ka_set_frames(int handle, const safe_frame_t *frames, unsigned int nframes);
void safe_ka_renew(int handle);
void safe_ka_stop(int handle);
void safe_ka_status(int handle, safe_ka_status_t *out);
