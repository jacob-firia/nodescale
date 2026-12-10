// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Int objects for the core's 64-bit values, allocating nothing when the value
// is a small int. Under MICROPY_LONGINT_IMPL_MPZ, mp_obj_new_int_from_ll and
// _from_ull build a long int on the heap whatever the value (py/objint_mpz.c),
// 32 B for a 0: the core's functions use these instead, so a reply decoded by
// nodescale.port.call_into, a property read, a count, allocate nothing while
// their values fit (TheoryOfOps.md 5.8).
#pragma once
#include <stdint.h>

#include "py/obj.h"

mp_obj_t nodescale_int64(int64_t v);
mp_obj_t nodescale_uint64(uint64_t v);
