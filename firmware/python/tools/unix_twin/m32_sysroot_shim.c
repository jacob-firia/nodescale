// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Linked into the heap twin's VM only when it is built against an unpacked
// i386 sysroot (unix_port.sh, M32_SYSROOT): glibc 2.38 and later carry fmodf
// and fmod for i386 only in the shared libm, and that build links statically.
float __ieee754_fmodf(float x, float y);
double __ieee754_fmod(double x, double y);

float fmodf(float x, float y) {
    return __ieee754_fmodf(x, y);
}

double fmod(double x, double y) {
    return __ieee754_fmod(x, y);
}
