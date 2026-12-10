// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* float_text: a float property's value as the CLI's write gives it in text
 * (dm_core.c's dm_write()).
 *
 * The text is a decimal with an optional sign, fraction and exponent: "21.5",
 * "-0.25", "1e-3". Hex, "nan", "inf" and underscores are refused, as is a
 * value past a float's range; one under it reads as 0 or a subnormal. A gateway's write
 * arrives as a CBOR float and never comes here.
 *
 * An image with the MicroPython VM reads it with MicroPython's own decimal
 * parser, the one float() uses, so libc's strtof and its strtod (about 6 KB
 * of the GBL) stay out of the image. An image with no VM has no MicroPython
 * to borrow it from: it defines NODE_NO_VM, and libc's strtof reads the same
 * text, correctly rounded where MicroPython's parser is within 2 ulp.
 *
 * Host tests: core/tests/test_float_text.c, built both ways.
 */
#pragma once

#include <ctype.h>
#include <math.h>
#include <stdbool.h>
#include <string.h>

#if defined(NODE_NO_VM)
#include <stdlib.h>
#else
#include "py/parsenum.h"
#endif

/** @p text as a float in @p out, or false (and @p out unchanged) when it is
 *  not a finite decimal. */
static inline bool float_text_parse(const char *text, float *out)
{
  const char *s = text + (*text == '+' || *text == '-');
  // A digit first, or a point and a digit: MicroPython's internal parser
  // reads "." or "e5" as 0, and its caller, float(), checks for digits too.
  if (!(isdigit((unsigned char)s[0]) || (s[0] == '.' && isdigit((unsigned char)s[1])))) {
    return false;
  }
  // MicroPython takes "1_000" as Python does; strtof never did.
  if (strchr(s, '_') != NULL) {
    return false;
  }
#if defined(NODE_NO_VM)
  // strtof reads hex too ("0x1p3"); a decimal has no x.
  if (strpbrk(s, "xX") != NULL) {
    return false;
  }
  char *end;
  float f = strtof(s, &end);
#else
  mp_float_t f;
  const char *end = mp_parse_float_internal(s, strlen(s), &f);
#endif
  if (end == NULL || *end != '\0' || !isfinite(f)) {
    return false;
  }
  *out = *text == '-' ? -f : f;
  return true;
}
