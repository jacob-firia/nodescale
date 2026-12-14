// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* bundle_z — a bundle in transit (core/ota/bundle.h, FPZ1) expanded into the
 * bundle, step by step, for the slot's check (fw_slot.c) to run in slices on
 * AppMain.
 *
 * The decoder is the LZMA SDK's (LzmaDec.c), which the port supplies. Its
 * dictionary and probabilities come from the C heap, never the VM's, at
 * bundle_z_begin(), and go back at bundle_z_end(): at most 64 KB and 16 KB,
 * held only while a bundle expands. The output goes to @p write in
 * word multiples at word offsets, the last piece padded with 0xFF, as the
 * slot takes it.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "bundle.h"

/** Where the bundle goes: @p len bytes at @p offset, both multiples of 4. */
typedef bool (*bundle_z_write_fn)(uint32_t offset, const uint8_t *buf, size_t len);

typedef enum {
  BUNDLE_Z_MORE,       /* call bundle_z_step() again */
  BUNDLE_Z_DONE,       /* the bundle is whole, and its CRC-32 the header's */
  BUNDLE_Z_FAILED,     /* bundle_z_why() says why */
} bundle_z_status_t;

/** Begin expanding the transit file of @p len bytes at @p src (the slot,
 *  memory-mapped), whose header @p z describes. False, with bundle_z_why(),
 *  when the heap has no room for its decoder. */
bool bundle_z_begin(const uint8_t *src, uint32_t len, const bundle_z_t *z, bundle_z_write_fn write);

/** Expand about @p out_bytes more of the bundle. */
bundle_z_status_t bundle_z_step(uint32_t out_bytes);

/** Give the decoder's memory back; safe to call at any time. */
void bundle_z_end(void);

/** Why the last begin or step failed. */
const char *bundle_z_why(void);
