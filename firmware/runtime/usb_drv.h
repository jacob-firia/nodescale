// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* usb_drv — the USB CDC ACM console, part of the NodeScale runtime (any image
 * with native USB and the usb_device_class_cdc_acm instance cdc_acm). Output is an
 * sl_iostream any task may write; input arrives through a receive task. The
 * Wi-SUN RCP keeps its own copy. */
#pragma once
#include "sl_iostream.h"
#include "cmsis_os2.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// 16 hex chars (64-bit unique device ID) + NUL.
#define USB_SERIAL_STR_LEN 17

// Storage backing SL_USBD_DEVICE_SERIAL_NUMBER_STRING; filled by
// usb_serial_init() from the chip's unique die ID so each board enumerates
// with a distinct iSerialNumber.
extern char usb_serial_str[USB_SERIAL_STR_LEN];

// Must run before sl_main_second_stage_init() so the SDK picks up the
// per-device value when it builds its USB string-descriptor table.
void usb_serial_init(void);

// True when the CDC class is enabled and the host asserts DTR — i.e. a terminal
// is actually attached. Writes are dropped when this is false.
bool usb_cdc_is_connected(void);

// The output stream. Its read always fails: input comes from usb_cdc_rx_start().
sl_iostream_t *usb_cdc_iostream_init(void);

// Receives each USB packet in the receive task. It must not return until it
// has taken every byte: blocking while its buffer is full is what applies
// backpressure to the host, so input is never dropped.
typedef void (*usb_cdc_rx_sink_t)(const uint8_t *data, size_t len);

// Start the receive task, which reads with no timeout and passes each packet
// to @p sink. Call once, after usb_cdc_iostream_init().
void usb_cdc_rx_start(usb_cdc_rx_sink_t sink, osPriority_t priority);

void await_usb_cdc_connection(int retries);
void usb_cdc_set_write_timeout(uint16_t timeout_ms);
