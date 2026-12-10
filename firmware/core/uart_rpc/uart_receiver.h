// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Receiver for UART-based RPC using COBS framing and CRC checking.
// This module reads bytes from UART, detects COBS frames, validates CRC,
// and dispatches complete messages to the RPC decoder.

#pragma once

#include "uart_rpc.h"

void uart_receiver_process(uart_rpc_context_t *context);
void uart_receiver_init(uart_rpc_context_t *context);
