# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The heap twin's VM: 32-bit, as the node's core, with modtwin.c reading the
# collector. M32_CFLAGS and M32_LDFLAGS are unix_port.sh's, for a machine
# without gcc-multilib (M32_SYSROOT).
FROZEN_MANIFEST = $(VARIANT_DIR)/manifest.py
SRC_C += $(VARIANT_DIR)/modtwin.c
CFLAGS += -m32 $(M32_CFLAGS)
LDFLAGS += -m32 -Wl,--wrap=gc_collect -Wl,--wrap=gc_alloc -Wl,--wrap=gc_realloc -Wl,--wrap=gc_free $(M32_LDFLAGS)
