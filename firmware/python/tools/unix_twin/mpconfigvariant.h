// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The heap twin's VM, which an application's heap test runs it in: the unix
// port built 32-bit (mpconfigvariant.mk) with what of
// firmware/node/mp/mpconfigport.h sets the size or number of objects
// in the heap, so the twin's heap holds what the node's does: words, blocks,
// floats and ints, the qstr pools' growth step, finalisers, ROMFS imported in
// place. Floats are in the object word, as on the node, so an application's
// float parity tests can run here too. An application's heap test can hold
// these settings to mpconfigport.h's.
#define MICROPY_FLOAT_IMPL (MICROPY_FLOAT_IMPL_FLOAT)
#define MICROPY_OBJ_REPR (MICROPY_OBJ_REPR_C)
#define MICROPY_LONGINT_IMPL (MICROPY_LONGINT_IMPL_MPZ)
#define MICROPY_CONFIG_ROM_LEVEL (MICROPY_CONFIG_ROM_LEVEL_EXTRA_FEATURES)
#define MICROPY_ALLOC_QSTR_ENTRIES_MAX (128)
#define MICROPY_ENABLE_FINALISER (1)
#define MICROPY_ENABLE_SOURCE_LINE (1)
#define MICROPY_VFS_ROM (1)
#include "../mpconfigvariant_common.h"
