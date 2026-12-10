// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// app_log for the host tests: the engine's log lines, printed only when the
// test is run with DM_TEST_VERBOSE set in the environment.
#pragma once
#include <stdio.h>
#include <stdlib.h>

// The SDK's numbers (app_log.h): severity falls as the number rises.
#define APP_LOG_LEVEL_CRITICAL 0
#define APP_LOG_LEVEL_ERROR    1
#define APP_LOG_LEVEL_WARNING  2
#define APP_LOG_LEVEL_INFO     3
#define APP_LOG_LEVEL_DEBUG    4

#define app_log_level(level, ...)                         \
  do {                                                    \
    (void)(level);                                        \
    if (getenv("DM_TEST_VERBOSE") != NULL) {              \
      printf(__VA_ARGS__);                                \
    }                                                     \
  } while (0)

#define app_log_info(...) app_log_level(APP_LOG_LEVEL_INFO, __VA_ARGS__)
