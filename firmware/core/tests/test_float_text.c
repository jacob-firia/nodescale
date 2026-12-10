// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The CLI's write of a float property (firmware/node/float_text.h) through
// MicroPython's own decimal parser (py/parsenum.c, built here against the
// reference port's mpconfigport.h): ordinary values, signs, exponents, a float's
// limits, its precision against the host's strtof (correctly rounded), and
// the forms it refuses, with the value left as it was. Built again with
// NODE_NO_VM, it checks the same through libc's strtof, as an image with no
// VM reads it (exact against the host's, then). The only float
// property type is PROP_TYPE_FLOAT, an IEEE-754 single; arrays are not
// written from the CLI.

#include <assert.h>
#include <float.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "float_text.h"

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

static bool reads(const char *text, float want)
{
  float f = -12345.0f;
  return float_text_parse(text, &f) && (f == want || (f == 0 && want == 0)) && signbit(f) == signbit(want);
}

static bool refused(const char *text)
{
  float f = -12345.0f;
  return !float_text_parse(text, &f) && f == -12345.0f;
}

// Units in the last place between two finite floats of the same sign.
static uint32_t ulps(float a, float b)
{
  int32_t ia, ib;
  memcpy(&ia, &a, 4);
  memcpy(&ib, &b, 4);
  return (uint32_t)(ia > ib ? ia - ib : ib - ia);
}

static void ordinary_values(void)
{
  CHECK(reads("0", 0.0f));
  CHECK(reads("1", 1.0f));
  CHECK(reads("21.5", 21.5f));
  CHECK(reads("0.25", 0.25f));
  CHECK(reads(".5", 0.5f));
  CHECK(reads("5.", 5.0f));
  CHECK(reads("+3", 3.0f));
  CHECK(reads("007", 7.0f));
  CHECK(reads("0.1", 0.1f));
  CHECK(reads("3.14159265", 3.14159265f));
  CHECK(reads("123456789", 123456789.0f));   // past a float's 24 bits: rounded
}

static void negatives(void)
{
  CHECK(reads("-0.25", -0.25f));
  CHECK(reads("-21.5", -21.5f));
  CHECK(reads("-0", -0.0f));
  CHECK(reads("-1e3", -1000.0f));
}

static void exponents(void)
{
  CHECK(reads("1e3", 1000.0f));
  CHECK(reads("1E3", 1000.0f));
  CHECK(reads("1e+3", 1000.0f));
  CHECK(reads("1e-3", 0.001f));
  CHECK(reads("2.5e-1", 0.25f));
  CHECK(reads("0.0001e4", 1.0f));
  CHECK(reads("1000e-3", 1.0f));
}

static void a_floats_limits(void)
{
  float f;
  CHECK(float_text_parse("3.4028235e38", &f) && f == FLT_MAX);
  CHECK(float_text_parse("-3.4028235e38", &f) && f == -FLT_MAX);
  CHECK(float_text_parse("1.17549435e-38", &f) && f == FLT_MIN);
  // Under a float's range: a subnormal, then 0.
  CHECK(float_text_parse("1.4e-45", &f) && f > 0 && f < FLT_MIN);
  CHECK(reads("1e-50", 0.0f));
  CHECK(reads("-1e-50", -0.0f));
  // Past it: refused, not stored as infinity as strtof did.
  CHECK(refused("3.5e38"));
  CHECK(refused("-1e39"));
  CHECK(refused("1e99999"));
}

static void refused_forms(void)
{
  static const char *const bad[] = {
      "", "+", "-", ".", "-.", "e5", "+e5", ".e1", "1e", "1e+", "1e-", "1.5x", "1,5", "1.2.3", "--1", "+-1",
      " 1", "1 ", "nan", "NaN", "-nan", "inf", "-inf", "Infinity", "0x10", "0x1p3", "0X1A", "1_000", "1e1_0",
      "true", "abc", "1j",
  };
  for (size_t i = 0; i < sizeof bad / sizeof bad[0]; i++) {
    if (!refused(bad[i])) {
      fprintf(stderr, "test_float_text: \"%s\" was not refused\n", bad[i]);
    }
    CHECK(refused(bad[i]));
  }
}

// Decimals of 1 to 9 significant digits against the host's strtof (correctly
// rounded), across a float's exponents and over the range a property takes
// (a setpoint, a temperature, a voltage: 1 to 7 digits, 1e-6 to 1e6). MicroPython
// rounds as float() does in an application (MICROPY_FLOAT_FORMAT_IMPL_APPROX):
// within 2 ulp, and within 1 over a property's range.
static uint32_t sweep(int max_digits, int exp_lo, int exp_hi, unsigned hist[3])
{
  uint32_t worst = 0;
  srand(1);
  for (int i = 0; i < 200000; i++) {
    char text[40];
    int digits = 1 + rand() % max_digits;
    long mant = 0;
    for (int d = 0; d < digits; d++) {
      mant = mant * 10 + rand() % 10;
    }
    int exp = exp_lo + rand() % (exp_hi - exp_lo + 1);
    snprintf(text, sizeof text, "%s%lde%d", rand() % 2 ? "-" : "", mant, exp);
    float want = strtof(text, NULL);
    if (!isfinite(want) || (want != 0 && fabsf(want) < FLT_MIN)) {
      continue;
    }
    float got;
    CHECK(float_text_parse(text, &got));
    uint32_t u = ulps(got, want);
    worst = u > worst ? u : worst;
    hist[u < 2 ? u : 2]++;
  }
  return worst;
}

static void precision(void)
{
  unsigned all[3] = {0}, props[3] = {0};
  uint32_t w_all = sweep(9, -38, 38, all);
  uint32_t w_props = sweep(7, -12, 6, props);
  printf("test_float_text: against strtof, a float's range: %u exact, %u 1 ulp, %u 2 ulp\n", all[0], all[1], all[2]);
  printf("test_float_text: against strtof, a property's range: %u exact, %u 1 ulp, %u 2 ulp\n", props[0], props[1],
         props[2]);
  CHECK(w_all <= 2);
  CHECK(w_props <= 1);
}

int main(void)
{
  ordinary_values();
  negatives();
  exponents();
  a_floats_limits();
  refused_forms();
  precision();
  printf("test_float_text: %d checks passed\n", s_checks);
  return 0;
}
