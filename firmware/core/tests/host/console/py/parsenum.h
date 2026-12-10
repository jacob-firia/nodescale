// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// MicroPython's decimal parser for test_console_busy, which dm_core.c's
// float_text.h calls; defined by the test. test_float_text checks the real one.
#pragma once
#include <stddef.h>
typedef float mp_float_t;
const char *mp_parse_float_internal(const char *str, size_t len, mp_float_t *res);
