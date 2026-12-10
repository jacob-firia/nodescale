// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* uart_console — a console on a UART iostream, part of the NodeScale runtime: the
 * input side usb_drv gives a native-USB image, for an image whose console is
 * a plain UART (a dev kit's VCOM). Output is the iostream itself, which any
 * task may write. */
#pragma once
#include "sl_iostream.h"
#include "cmsis_os2.h"
#include <stddef.h>
#include <stdint.h>

// Receives what the UART received, in the receive task. It may block while
// its buffer is full; bytes that arrive meanwhile wait in the iostream's
// receive buffer, and beyond that are lost (no flow control).
typedef void (*uart_console_rx_sink_t)(const uint8_t *data, size_t len);

// The iostream instance named @p name (e.g. "vcom"), with blocking reads.
sl_iostream_t *uart_console_init(const char *name);

// The same, for a stream the image set up itself (wp2_fg25_app's hat build).
sl_iostream_t *uart_console_init_stream(sl_iostream_t *stream);

// Start the receive task, which passes each read to @p sink. Call once, after
// uart_console_init().
void uart_console_rx_start(uart_console_rx_sink_t sink, osPriority_t priority);
