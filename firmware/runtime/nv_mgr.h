// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* NVM3 Manager for Feature Set Persistence
 *
 * This module manages NVM3 storage for feature set properties that are marked
 * with the PROP_ACCESS_NV flag. It provides functions to commit (write) and
 * restore (read) persistent properties from nonvolatile flash storage.
 *
 * NVM3 Key Allocation:
 *   The Silabs reserved "user NVM3" region is 0x00000 - 0x0FFFF. A
 *   persisted property's key is
 *
 *     (feature_cbor_key << 8) | prop_cbor_key
 *
 *   so feature/prop IDs read directly in hexadecimal. The image's generated
 *   features.h names the layout (FEATURES_NV_*, see Key Range Definitions):
 *   the highest feature and property keys that persist, and the first key of
 *   the image's own records, above every persisted property.
 *
 *   Part of the NodeScale runtime, compiled by every image of the node with a data
 *   model. The image's own records are named by the image.
 *
 * Usage:
 *   - Call restore_nv() after data_model_init() to load saved values
 *   - Call nv_restore_set() after registering a set
 *   - Call commit_nv() after processing desired properties to persist changes
 */

#ifndef NV_MGR_H
#define NV_MGR_H

#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include "sl_status.h"
#include "features.h"

// =============================================================================
//                              Key Range Definitions
// =============================================================================

// The image's key layout: a data model generated with an NV layout
// (features_desc.py --nv-layout) defines FEATURES_NV_* in features.h. The
// 'extended' layout persists feature keys up to 0xEF and keeps the image's
// own records from 0x0F000 up. Once an image ships, its layout is fixed: its
// keys are already in the field's flash.
#if !defined(FEATURES_NV_MAX_FEATURE_KEY) || !defined(FEATURES_NV_MAX_PROP_KEY) || !defined(FEATURES_NV_KEY_USER_MIN)
#error "features.h names no NV layout: generate it with features_desc.py --nv-layout"
#endif

// NVM3 key range for feature set properties
#define NV_KEY_FEATURE_MIN      0x00000     // Feature key 0, prop key 0
#define NV_KEY_FEATURE_MAX      NV_KEY(FEATURES_NV_MAX_FEATURE_KEY, FEATURES_NV_MAX_PROP_KEY)

// NVM3 key range for other user-defined parameters
#define NV_KEY_USER_MIN         FEATURES_NV_KEY_USER_MIN    // Start of user-defined keys
#define NV_KEY_USER_MAX         0x0FFFF     // End of user NVM3 region

// User-defined NVM3 keys. The image names its own records; the feature mask
// is every data-model image's, so it is named here, at offset 2.
#define NV_KEY_FEATURE_MASK     (NV_KEY_USER_MIN + 2)   // the mask an older core's `features set` stored; deleted at boot, never reused

// Compute NVM3 key from feature and property CBOR keys
#define NV_KEY(feature_key, prop_key) (((feature_key) << 8) | (prop_key))

// Maximum feature and property keys supported
#define NV_MAX_FEATURE_KEY      FEATURES_NV_MAX_FEATURE_KEY
#define NV_MAX_PROP_KEY         FEATURES_NV_MAX_PROP_KEY

// =============================================================================
//                              Public Functions
// =============================================================================

/**
 * @brief Commit all NV-flagged properties to NVM3 storage
 *
 * Traverses every set present (compiled and registered) and writes any properties marked with
 * PROP_ACCESS_NV to NVM3 storage, skipping those whose record already holds the value. The NVM3 key is computed as:
 *   key = (feature_cbor_key << 8) | prop_cbor_key
 *
 * @return SL_STATUS_OK on success, or an error code if any write fails
 *         (partial writes may have occurred on error)
 */
sl_status_t commit_nv(void);

/**
 * @brief Restore all NV-flagged properties from NVM3 storage
 *
 * Traverses every set present and reads any properties marked with
 * PROP_ACCESS_NV from NVM3 storage. Properties not found in NVM3
 * are left at their current (default) values.
 *
 * Call after data_model_init() to hydrate the compiled-in sets; a set
 * registered later is restored by nv_restore_set().
 *
 * @return SL_STATUS_OK on success (missing keys are not errors),
 *         or an error code if a read fails for an existing key
 */
sl_status_t restore_nv(void);

/**
 * @brief Restore one set's NV properties: a set just registered (data_model.h)
 *
 * A property whose record is missing, or of another size (an earlier schema
 * gave it another type or length), keeps the value it has.
 *
 * @return SL_STATUS_OK, or the last read error
 */
sl_status_t nv_restore_set(const feature_set_t *fs);

/**
 * @brief Whether the registered sets' NV properties are restored and committed
 * Their records belong to one application pack: a key may mean another set in
 * another pack (TheoryOfOps.md 5.3). While an application of another pack runs on
 * trial, they are neither read nor written, so a rollback finds them as they
 * were. The compiled sets' are always kept. On at boot.
 */
void nv_set_app_sets_kept(bool kept);

/**
 * @brief Whether the running application's pack owns the application records
 * nv_set_app_sets_kept()'s last word. An image that keeps records of the
 * application's own beside the sets' (the node's nodescale.nv) follows it too.
 */
bool nv_app_sets_kept(void);

/**
 * @brief Delete every record of a set not compiled into the image
 * For an application of another pack, once it is the one installed: the last
 * pack's settings mean nothing to it.
 * @return the number of records deleted
 */
uint32_t nv_purge_app_sets(void);

/**
 * @brief Get count of properties that would be committed/restored
 *
 * @return Number of properties with PROP_ACCESS_NV flag set
 */
uint32_t nv_get_property_count(void);

/**
 * @brief Get the number of bytes a property occupies in NVM3
 *
 * The authority on NV record width — commit_nv()/restore_nv() size every read
 * and write with it. Exposed so the SIL's NV-invariant harness measures the
 * same bytes rather than maintaining a parallel PropType switch that would
 * silently disagree when a new type is added.
 *
 * @param prop Property descriptor
 * @return Size in bytes, or 0 for an unknown type
 */
size_t nv_prop_size(const prop_descriptor_t *prop);

#endif // NV_MGR_H
