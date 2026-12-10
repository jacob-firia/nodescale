// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* dm_schema — reading the schema blob an application registers a feature set
 * from (TheoryOfOps.md 5.3, 5.4).
 *
 * The blob is generated from shared/features_desc.py (--generate-mpy writes
 * it into nodescale_features/<set>.py as SCHEMA); its layout is documented beside
 * FeatureRegistry.schema_blob() in shared/feature_encoder.py, and the two
 * change together. This module only reads and checks it: data_model.c builds
 * the set from what it reads.
 */

#ifndef DM_SCHEMA_H
#define DM_SCHEMA_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define DM_SCHEMA_VERSION   1
#define DM_SCHEMA_NO_COUNT  0xFF   // count_index of a property with no count property
#define DM_SCHEMA_NO_POSITION 0xFF // a set with no enable-mask position (TheoryOfOps.md 5.3)

typedef struct {
  uint8_t set_key;
  uint8_t position;        // enable-mask bit, or DM_SCHEMA_NO_POSITION; the
                           // engine ignores it: a registered set takes no bit
  uint8_t prop_count;
  uint8_t name_len;
  const char *name;        // not terminated; inside the blob
  uint32_t hash;           // FNV-1a over the whole blob
} dm_schema_set_t;

typedef struct {
  uint8_t key;
  uint8_t type;            // prop_type_t
  uint8_t access;          // PROP_ACCESS_* flags
  uint8_t change_detect;   // change_detect_t
  uint16_t array_count;    // 0 for a scalar
  uint8_t count_index;     // the property holding the array's length, or DM_SCHEMA_NO_COUNT
  uint8_t name_len;
  const char *name;        // not terminated; inside the blob
  uint8_t init[8];         // f32 then zeros for a float, else a little-endian i64
} dm_schema_prop_t;

typedef struct {
  const uint8_t *blob;
  size_t len;
  size_t pos;
  uint8_t index;
} dm_schema_cursor_t;

/**
 * Read and check the whole blob: its version and lengths, and every property
 * on its own and against the others (types, flags, unique keys, array counts
 * and their count properties). It does not check the set against the model
 * or the NV layout; data_model_register() does.
 *
 * @param set    Out: the set's header.
 * @param cursor Out: positioned at the first property, for dm_schema_next().
 * @param why    Out: on failure, a static string saying what is wrong.
 * @return true when the blob is sound.
 */
bool dm_schema_open(const uint8_t *blob, size_t len, dm_schema_set_t *set,
                    dm_schema_cursor_t *cursor, const char **why);

/** The next property of a blob dm_schema_open() accepted; false after the last. */
bool dm_schema_next(dm_schema_cursor_t *cursor, dm_schema_prop_t *prop);

#endif /* DM_SCHEMA_H */
