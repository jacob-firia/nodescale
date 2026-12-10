// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// MicroPython HAL for the core on the main SoC (mphalport.h).
//
// The microsecond timer comes from an earlier MicroPython port for these
// parts (TheoryOfOps.md 8.4 rule 4).

#include "py/mphal.h"
#include "py/runtime.h"
#include "py/stream.h"
#include "shared/runtime/pyexec.h"

#include "console.h"
#include "net_core.h"
#include "em_system_generic.h"
#include "sl_se_manager.h"
#include "sl_se_manager_entropy.h"
#include "sl_iostream.h"
#include "sl_sleeptimer.h"
#include "sl_udelay.h"
#include "em_cmu.h"
#include "em_timer.h"

// A free-running 32-bit TIMER at 1 MHz behind ticks_us. The sleeptimer's
// 30.5 us step would make time_pulse_us useless. TIMER0 is one of the main SoC's
// two 32-bit TIMERs; nothing else in the image uses it (the Wi-SUN stack leaves it free).
#define US_TIMER        TIMER0
#define US_TIMER_CLOCK  cmuClock_TIMER0

// The longest the VM blocks before its event hook runs again, so the heartbeat
// keeps beating while Python waits.
#define WFE_MAX_MS      500

#define CHAR_CTRL_A 0x01
#define CHAR_CTRL_C 0x03
#define CHAR_CTRL_X 0x18

static uint32_t s_sleeptimer_hz = 32768;

// Once: the core's safe outputs (safe_out_boot()) start it before the VM does.
void mp_hal_port_init(void)
{
  static bool started;
  if (started) {
    return;
  }
  started = true;
  s_sleeptimer_hz = sl_sleeptimer_get_timer_frequency();

  CMU_ClockEnable(US_TIMER_CLOCK, true);
  // CFG.PRESC divides by PRESC + 1, so 1 MHz is exact from the 39 MHz HFXO. Read
  // the branch rather than assume it, so a clock-tree change shows as drift.
  uint32_t div = (CMU_ClockFreqGet(US_TIMER_CLOCK) + 500000u) / 1000000u;
  if (div == 0) {
    div = 1;
  } else if (div > 1024) {
    div = 1024;
  }
  TIMER_Init_TypeDef init = TIMER_INIT_DEFAULT;
  init.prescale = (TIMER_Prescale_TypeDef)(div - 1);
  TIMER_Init(US_TIMER, &init);
  // After TIMER_Init, which sets EN: a Series 2 TIMER ignores TOP while disabled.
  TIMER_TopSet(US_TIMER, 0xFFFFFFFFu);
}

// ------------------------------------------------------------------ time

mp_uint_t mp_hal_ticks_ms(void)
{
  return (mp_uint_t)(sl_sleeptimer_get_tick_count64() * 1000u / s_sleeptimer_hz);
}

// Used raw: the counter wraps at 2^32 us, a multiple of the 2^30 ticks period
// time.ticks_diff() needs.
mp_uint_t mp_hal_ticks_us(void)
{
  return US_TIMER->CNT;
}

mp_uint_t mp_hal_ticks_cpu(void)
{
  return US_TIMER->CNT;
}

// The gateway's clock once an advertisement has set it, else time since boot
// (modtime_port.c).
uint64_t mp_hal_time_ns(void)
{
  uint64_t ms = net_core_utc_ms();
  if (ms == 0) {
    ms = sl_sleeptimer_get_tick_count64() * 1000u / s_sleeptimer_hz;
  }
  return ms * 1000000u;
}

// random's seed: 32 bits from the Secure Engine's TRNG. Should the SE fail,
// the EUI-64 and the microsecond timer, which at least differ between nodes.
uint32_t mp_hal_random_seed(void)
{
  uint32_t seed = 0;
  sl_se_command_context_t ctx;
  if (sl_se_init() != SL_STATUS_OK || sl_se_init_command_context(&ctx) != SL_STATUS_OK
      || sl_se_get_random(&ctx, &seed, sizeof seed) != SL_STATUS_OK) {
    uint64_t uid = SYSTEM_GetUnique();
    seed = (uint32_t)uid ^ (uint32_t)(uid >> 32) ^ US_TIMER->CNT;
  }
  return seed;
}

void mp_hal_delay_us(mp_uint_t us)
{
  sl_udelay_wait(us);
}

// Busy, on the 1 MHz timer: exact to a microsecond, and it keeps counting with
// interrupts masked (mp_hal_quiet_timing_enter()).
void mp_hal_delay_us_fast(mp_uint_t us)
{
  uint32_t start = US_TIMER->CNT;
  while (US_TIMER->CNT - start < us) {
  }
}

void mp_hal_delay_ms(mp_uint_t ms)
{
  mp_uint_t start = mp_hal_ticks_ms();
  for (;;) {
    mp_uint_t elapsed = mp_hal_ticks_ms() - start;
    if (elapsed >= ms) {
      break;
    }
    mp_event_wait_ms(ms - elapsed);
  }
}

// --------------------------------------------------------------- console

void mp_hal_set_interrupt_char(int c)
{
  console_set_interrupt_char(c);
}

// The bytes for the REPL. Two control characters are the core's, not
// Python's: a handover from the CLI arrives as Ctrl-C (a fresh prompt, any
// half-typed line dropped), then Ctrl-A if raw mode was asked for; and Ctrl-X
// in the friendly REPL hands the console back to the CLI, leaving the REPL
// waiting here for the next handover.
int mp_hal_stdin_rx_chr(void)
{
  static int s_pending = -1;
  for (;;) {
    bool raw = false;
    if (console_vm_handover(&raw)) {
      s_pending = raw ? CHAR_CTRL_A : -1;
      return CHAR_CTRL_C;
    }
    if (s_pending >= 0) {
      int c = s_pending;
      s_pending = -1;
      return c;
    }
    int c = console_vm_getc();
    if (c == CHAR_CTRL_X && pyexec_mode_kind == PYEXEC_MODE_FRIENDLY_REPL) {
      mp_hal_stdout_tx_str("\r\n");
      console_give_to_cli();
      continue;
    }
    if (c >= 0) {
      return c;
    }
    mp_event_wait_indefinite();
  }
}

uintptr_t mp_hal_stdio_poll(uintptr_t poll_flags)
{
  // Writes never block for long: the USB stream drops output with no host.
  return poll_flags & MP_STREAM_POLL_WR;
}

static char *s_capture;
static size_t s_capture_size;
static size_t s_capture_len;

void mp_hal_stdout_capture(char *buf, size_t size)
{
  s_capture = buf;
  s_capture_size = size;
  s_capture_len = 0;
  if (buf != NULL && size > 0) {
    buf[0] = '\0';
  }
}

// Dropped while the USB update session holds the console: a line in the
// middle of its frames would corrupt them (console.h).
mp_uint_t mp_hal_stdout_tx_strn(const char *str, size_t len)
{
  if (s_capture != NULL) {
    for (size_t i = 0; i < len && s_capture_len + 1 < s_capture_size; i++) {
      if (str[i] != '\r') {
        s_capture[s_capture_len++] = str[i];
      }
    }
    s_capture[s_capture_len] = '\0';
    return len;
  }
  if (console_owner() == CONSOLE_DFU) {
    return len;
  }
  (void)sl_iostream_write(sl_iostream_get_default(), str, len);
  return len;
}

// ------------------------------------------------------------ the VM's waits

// Defined in vm.c: sleeps the VM task until woken or the timeout passes.
void vm_wait(uint32_t timeout_ms);

void mp_hal_wfe(int timeout_ms)
{
  uint32_t ms = (timeout_ms < 0 || timeout_ms > WFE_MAX_MS) ? WFE_MAX_MS : (uint32_t)timeout_ms;
  vm_wait(ms);
}
