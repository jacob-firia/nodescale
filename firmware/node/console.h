// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* console — the console, shared by the CLI and the Python REPL
 * (TheoryOfOps.md 5.7). On the node it is the main SoC's USB
 * (runtime/usb_drv); on the dev kit image, dk_fg25_app, the kit's virtual COM
 * port (runtime/uart_console).
 *
 * The input's receive task fills one ring; whoever owns the console reads it. The
 * CLI owns it at boot; `py` or Ctrl-A at an empty CLI prompt hands it to the
 * VM, and Ctrl-X in the friendly REPL hands it back. `dfu` hands it to the
 * USB update session (usb_dfu.c), which hands it back when it ends. Python's
 * output and the CLI's go straight to the output stream. The log does too, but
 * only while the CLI owns the console: a line in the middle of the raw REPL's
 * byte protocol breaks mpremote, so while the REPL or the session has it the
 * log is dropped, and counted; while the session has it Python's output is
 * dropped too (mphalport.c).
 */
#pragma once
#include "sl_iostream.h"
#include "cmsis_os2.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef enum {
  CONSOLE_CLI,
  CONSOLE_VM,
  CONSOLE_DFU,
} console_owner_t;

// Called in the receive task. wake: bytes arrived for the VM. interrupt: the
// interrupt character arrived while the VM owns the console.
typedef struct {
  void (*wake)(void);
  void (*interrupt)(void);
} console_vm_hooks_t;

// Where the console's input comes from: starts a receive task that passes
// each read to @p sink, which blocks rather than drops while the ring is full
// (usb_cdc_rx_start, uart_console_rx_start).
typedef void (*console_rx_start_t)(void (*sink)(const uint8_t *data, size_t len),
                                   osPriority_t priority);

// Start the input's receive task feeding the ring. @p out is the console's output.
void console_init(sl_iostream_t *out, console_rx_start_t rx_start,
                  const console_vm_hooks_t *vm_hooks);

// The console's output, a line at a time: @p out, with each line kept whole
// against other tasks' writes (console.c, "Lines"). The image's default stream.
sl_iostream_t *console_out_stream(void);

// The stream for the log: the console's output, a line at a time, while the
// CLI owns the console.
sl_iostream_t *console_log_stream(void);

console_owner_t console_owner(void);

// Hand the console to the VM. @p raw asks the REPL for raw mode, as Ctrl-A
// at an empty prompt does (what mpremote sends).
void console_give_to_vm(bool raw);

// Hand the console back to the CLI.
void console_give_to_cli(void);

// Hand the console to the USB update session (usb_dfu.c). AppMain.
void console_give_to_dfu(void);

// Write @p len bytes to the console's output whoever owns it: the session's
// frames.
void console_write_raw(const void *buf, size_t len);

// The next byte for the current owner, or -1: none queued, or the caller does
// not own the console. Never blocks.
int console_cli_getc(void);
int console_vm_getc(void);
int console_dfu_getc(void);

// True once after each console_give_to_vm(); @p raw says whether raw mode was asked for.
bool console_vm_handover(bool *raw);

// True once after each console_give_to_cli(). @p dropped: log writes dropped
// while the VM or the session owned the console.
bool console_cli_handover(uint32_t *dropped);

// The byte that interrupts Python while the VM owns the console, or -1.
void console_set_interrupt_char(int c);
