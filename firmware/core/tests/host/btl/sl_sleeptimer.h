// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The sleeptimer for the host tests (test_fw_slot): a tick the test advances.
#pragma once
#include <stdint.h>

uint64_t sl_sleeptimer_get_tick_count64(void);
uint32_t sl_sleeptimer_ms_to_tick(uint16_t time_ms);
uint32_t sl_sleeptimer_tick_to_ms(uint32_t tick);
