// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The console's input ring and its owner (console.h).

#include "console.h"
#include "cmsis_os2.h"
#include "sl_core.h"
#include <stddef.h>

// 2 KB is latency headroom, not a correctness bound: a full ring blocks the
// receive task, which stops the host sending (TheoryOfOps.md 8.4 rule 2).
#define RING_SIZE  2048u   // a power of two
#define RING_MASK  (RING_SIZE - 1u)

// Above the VM, so a busy VM cannot starve input it will need, and below
// AppMain, so a burst of input cannot delay the gateway protocol.
#define RX_TASK_PRIORITY  osPriorityNormal

// Single producer (the receive task) writes head; the owner reads tail. The
// barriers keep each byte's store or load on the right side of the index update.
#define BARRIER() __asm volatile("" ::: "memory")
static uint8_t s_ring[RING_SIZE];
static volatile uint32_t s_head;
static volatile uint32_t s_tail;

static volatile console_owner_t s_owner = CONSOLE_CLI;
static volatile bool s_vm_handover;
static volatile bool s_vm_raw;
static volatile bool s_cli_handover;
static volatile int s_interrupt_char = -1;
static console_vm_hooks_t s_vm_hooks;
static sl_iostream_t *s_out;
static sl_iostream_t s_out_stream;
static sl_iostream_t s_log_stream;
static volatile uint32_t s_log_dropped;

static void rx_sink(const uint8_t *data, size_t len)
{
  bool queued = false;
  for (size_t i = 0; i < len; i++) {
    if (s_owner == CONSOLE_VM && data[i] == s_interrupt_char) {
      s_vm_hooks.interrupt();
      continue;
    }
    // Backpressure, never drop: wait for the owner to make room. On USB the
    // next read is not armed until this packet is queued, so the host waits too.
    while (s_head - s_tail >= RING_SIZE) {
      if (s_owner == CONSOLE_VM) {
        s_vm_hooks.wake();
      }
      osDelay(1);
    }
    s_ring[s_head & RING_MASK] = data[i];
    BARRIER();
    s_head++;
    queued = true;
  }
  if (queued && s_owner == CONSOLE_VM) {
    s_vm_hooks.wake();
  }
}

// Lines. Every writer reaches the console a character at a time (the SDK's
// printf and app_log's prefix and message alike), so without a lock two tasks
// printing at once interleave character by character: the Wi-SUN event task's
// own prints against AppMain's log of the same join state, for one. A line
// belongs to the task that wrote its first character until it writes '\n'.
// Two bounds keep a writer from stalling anyone for long: a line is free once
// it is LINE_HOLD_MS old and nothing was added to it over a waiter's last 1 ms
// poll (the "node> " prompt, an echoed keystroke), and a task waits at most
// LINE_WAIT_MS for another's line, then writes anyway. A character takes about
// 0.3 ms on the USB console, so LINE_WAIT_MS covers a line of some 300.
//
// The owner's own writes never read the clock: Micrium's tick count reads the
// sleeptimer's hardware, and at two reads a character it cost an 800-byte
// print 25 ms. A line's start is stamped once; each write only bumps a count.
#define LINE_HOLD_MS   20U
#define LINE_WAIT_MS  100U
static osThreadId_t s_line_owner;
static uint32_t s_line_ms;       // when the owner took the line
static uint32_t s_line_writes;   // the owner's writes, for a waiter to see progress

// Waits until the line is free or @p me holds it, within the bounds, and takes it.
static void line_take(osThreadId_t me)
{
  if (s_line_owner == me) {
    return;   // only @p me ends its own hold; a steal is harmless here
  }
  uint32_t start = osKernelGetTickCount();
  uint32_t seen = 0;
  bool polled = false;
  for (;;) {
    uint32_t now = osKernelGetTickCount();
    CORE_DECLARE_IRQ_STATE;
    CORE_ENTER_CRITICAL();
    bool idle = polled && s_line_writes == seen && now - s_line_ms >= LINE_HOLD_MS;
    if (s_line_owner == NULL || idle || now - start >= LINE_WAIT_MS) {
      s_line_owner = me;
      s_line_ms = now;
      CORE_EXIT_CRITICAL();
      return;
    }
    seen = s_line_writes;
    CORE_EXIT_CRITICAL();
    osDelay(1);
    polled = true;
  }
}

static sl_status_t out_write(void *context, const void *buffer, size_t len)
{
  (void)context;
  if (CORE_InIrqContext() || osKernelGetState() != osKernelRunning) {
    return sl_iostream_write(s_out, buffer, len);
  }
  osThreadId_t me = osThreadGetId();
  line_take(me);
  sl_status_t status = sl_iostream_write(s_out, buffer, len);
  CORE_DECLARE_IRQ_STATE;
  CORE_ENTER_CRITICAL();
  if (s_line_owner == me) {
    s_line_writes++;
    if (len > 0 && ((const char *)buffer)[len - 1] == '\n') {
      s_line_owner = NULL;
    }
  }
  CORE_EXIT_CRITICAL();
  return status;
}

static sl_status_t log_write(void *context, const void *buffer, size_t len)
{
  (void)context;
  if (s_owner != CONSOLE_CLI) {
    s_log_dropped++;
    return SL_STATUS_OK;
  }
  return out_write(NULL, buffer, len);
}

void console_init(sl_iostream_t *out, console_rx_start_t rx_start,
                  const console_vm_hooks_t *vm_hooks)
{
  s_out = out;
  s_out_stream.write = out_write;
  s_log_stream.write = log_write;
  s_vm_hooks = *vm_hooks;
  rx_start(rx_sink, RX_TASK_PRIORITY);
}

sl_iostream_t *console_out_stream(void)
{
  return &s_out_stream;
}

sl_iostream_t *console_log_stream(void)
{
  return &s_log_stream;
}

console_owner_t console_owner(void)
{
  return s_owner;
}

void console_give_to_vm(bool raw)
{
  s_log_dropped = 0;
  s_vm_raw = raw;
  s_vm_handover = true;
  s_owner = CONSOLE_VM;
  s_vm_hooks.wake();
}

void console_give_to_cli(void)
{
  s_cli_handover = true;
  s_owner = CONSOLE_CLI;
}

void console_give_to_dfu(void)
{
  s_log_dropped = 0;
  s_owner = CONSOLE_DFU;
}

void console_write_raw(const void *buf, size_t len)
{
  (void)sl_iostream_write(s_out, buf, len);
}

static int ring_getc(console_owner_t reader)
{
  if (s_owner != reader || s_tail == s_head) {
    return -1;
  }
  int c = s_ring[s_tail & RING_MASK];
  BARRIER();
  s_tail++;
  return c;
}

int console_cli_getc(void)
{
  return ring_getc(CONSOLE_CLI);
}

int console_vm_getc(void)
{
  return ring_getc(CONSOLE_VM);
}

int console_dfu_getc(void)
{
  return ring_getc(CONSOLE_DFU);
}

bool console_vm_handover(bool *raw)
{
  if (!s_vm_handover || s_owner != CONSOLE_VM) {
    return false;
  }
  s_vm_handover = false;
  *raw = s_vm_raw;
  return true;
}

bool console_cli_handover(uint32_t *dropped)
{
  if (!s_cli_handover || s_owner != CONSOLE_CLI) {
    return false;
  }
  s_cli_handover = false;
  *dropped = s_log_dropped;
  return true;
}

void console_set_interrupt_char(int c)
{
  s_interrupt_char = c;
}
