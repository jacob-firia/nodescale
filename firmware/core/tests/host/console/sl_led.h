// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The SDK's LED driver for test_console_busy: led_mgr.h names its type, and
// sys_core.c's identify tick calls only led_mgr's pattern calls, which the
// test defines.
#pragma once
typedef struct sl_led sl_led_t;
