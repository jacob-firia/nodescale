// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The SDK's EMU for test_console_busy: the die temperature dm_core.c's
// node tick reads, defined by the test.
#pragma once
float sl_hal_emu_get_temperature(void);
