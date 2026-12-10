// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// core_port's critical section and log line for the host tests: one thread,
// so the section is empty; the line is printed only with DM_TEST_VERBOSE set,
// as host/app_log.h prints.
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "core_port.h"

uint32_t core_crit_enter(void)
{
  return 0;
}

void core_crit_exit(uint32_t state)
{
  (void)state;
}

// The lines since the process began, for a test to look for one
// (core_log_host_seen()); the oldest dropped once it fills.
static char s_lines[8192];

void core_log_vprint(uint8_t level, const char *fmt, va_list ap)
{
  (void)level;
  va_list again;
  va_copy(again, ap);
  char line[256];
  (void)vsnprintf(line, sizeof line, fmt, again);
  va_end(again);
  size_t have = strlen(s_lines), n = strlen(line);
  if (have + n + 1 > sizeof s_lines) {
    s_lines[0] = '\0';
  }
  strncat(s_lines, line, sizeof s_lines - strlen(s_lines) - 1);
  if (getenv("DM_TEST_VERBOSE") != NULL) {
    vprintf(fmt, ap);
  }
}

bool core_log_host_seen(const char *text)
{
  return strstr(s_lines, text) != NULL;
}
