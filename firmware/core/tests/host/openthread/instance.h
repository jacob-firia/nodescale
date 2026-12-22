// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// OpenThread for the host tests: the instance and error type a module under
// test names, declared here; the test defines the calls it makes.
#pragma once
#include <stdint.h>

typedef struct otInstance otInstance;

typedef enum {
  OT_ERROR_NONE = 0,
  OT_ERROR_FAILED = 1,
  OT_ERROR_INVALID_ARGS = 7,
  OT_ERROR_NOT_FOUND = 23,
} otError;
