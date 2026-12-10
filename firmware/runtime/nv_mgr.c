// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* NVM3 Manager for Feature Set Persistence
 *
 * This module manages NVM3 storage for feature set properties that are marked
 * with the PROP_ACCESS_NV flag. It provides functions to commit (write) and
 * restore (read) persistent properties from nonvolatile flash storage.
 *
 * NVM3 Key Allocation:
 *   The Silabs reserved "user NVM3" region is 0x00000 - 0x0FFFF. We will use
 *   max 64 feature sets, consuming: 0x00000(f=0,p=0) - 0x03F3F(f=63,p=63).
 *   This keeps it convenient to see feature/prop IDs in hexadecimal format,
 *   but also allows other user-defined NV params to be stored in the range
 *   0x04000-0x0FFFF.
 *
 *   Key format: (feature_cbor_key << 8) | prop_cbor_key
 *   - Bits 13:8 = feature set CBOR key (0-63)
 *   - Bits 7:0  = property CBOR key (0-63)
 */

#include "nv_mgr.h"
#include "data_model.h"
#include "features.h"
#include "nvm3_default.h"
#include "nvm3_default_config.h"
#include "app_log.h"
#include "log_ring.h"
#include <string.h>

// =============================================================================
//                              Static Helpers
// =============================================================================

size_t nv_prop_size(const prop_descriptor_t *prop)
{
    return data_model_value_size(prop);
}

/**
 * @brief True when NVM3 already holds exactly these bytes under @p key
 */
static bool record_holds(nvm3_ObjectKey_t key, const void *data, size_t size)
{
    uint8_t stored[NVM3_DEFAULT_MAX_OBJECT_SIZE];
    uint32_t obj_type;
    size_t obj_len;
    if (size > sizeof stored
        || nvm3_getObjectInfo(nvm3_defaultHandle, key, &obj_type, &obj_len) != ECODE_NVM3_OK
        || obj_type != NVM3_OBJECTTYPE_DATA || obj_len != size
        || nvm3_readData(nvm3_defaultHandle, key, stored, size) != ECODE_NVM3_OK) {
        return false;
    }
    return memcmp(stored, data, size) == 0;
}

/**
 * @brief Get pointer to property data within feature set
 */
static void* get_prop_ptr(const feature_set_t *fs, const prop_descriptor_t *prop)
{
    return (uint8_t *)fs->data + prop->offset;
}

// Whether registered sets' records are read and written (nv_set_app_sets_kept()).
static bool s_app_sets_kept = true;

static bool set_kept(const feature_set_t *fs)
{
    return s_app_sets_kept || data_model_is_compiled(fs);
}

void nv_set_app_sets_kept(bool kept)
{
    s_app_sets_kept = kept;
}

bool nv_app_sets_kept(void)
{
    return s_app_sets_kept;
}

uint32_t nv_purge_app_sets(void)
{
    // One feature key at a time: a set has at most 64 properties, and NVM3
    // enumerates in no particular order, so a range is read whole or not at all.
    nvm3_ObjectKey_t keys[FEATURE_SET_MAX_PROPERTIES];
    uint32_t deleted = 0;
    for (int f = 0; f <= NV_MAX_FEATURE_KEY; f++) {
        const feature_set_t *fs = data_model_find(f);
        if (fs != NULL && data_model_is_compiled(fs)) {
            continue;
        }
        size_t n = nvm3_enumObjects(nvm3_defaultHandle, keys, sizeof keys / sizeof keys[0], NV_KEY(f, 0),
                                    NV_KEY(f, NV_MAX_PROP_KEY));
        for (size_t i = 0; i < n; i++) {
            if (nvm3_deleteObject(nvm3_defaultHandle, keys[i]) == SL_STATUS_OK) {
                deleted++;
            }
        }
    }
    app_log_level(APP_LOG_LEVEL_INFO, "NV: %lu records of the last application pack deleted\n",
                  (unsigned long)deleted);
    return deleted;
}

// =============================================================================
//                              Public Functions
// =============================================================================

sl_status_t commit_nv(void)
{
    sl_status_t status;
    sl_status_t overall_status = SL_STATUS_OK;
    uint32_t commit_count = 0;
    uint32_t error_count = 0;
    
    app_log_level(APP_LOG_LEVEL_DEBUG, "NV: Committing persistent properties to NVM3\n");
    
    // Traverse every set present, compiled and registered
    for (size_t i = 0; i < data_model_set_count(); i++) {
        const feature_set_t *fs = data_model_set_at(i);
        if (!set_kept(fs)) {
            continue;
        }
        
        // Validate feature key is in range
        if (fs->cbor_key > NV_MAX_FEATURE_KEY) {
            core_log(APP_LOG_LEVEL_WARNING, 
                "NV: Feature '%s' key %d exceeds max %d, skipping\n",
                fs->name, fs->cbor_key, NV_MAX_FEATURE_KEY);
            continue;
        }
        
        // Traverse all properties in this feature set
        for (size_t j = 0; j < fs->prop_count; j++) {
            const prop_descriptor_t *prop = &fs->props[j];
            
            // Skip non-NV properties
            if (!PROP_IS_NV(prop->access)) {
                continue;
            }
            
            // Validate property key is in range
            if (prop->cbor_key > NV_MAX_PROP_KEY) {
                core_log(APP_LOG_LEVEL_WARNING,
                    "NV: Property '%s.%s' key %d exceeds max %d, skipping\n",
                    fs->name, prop->cbor_name, prop->cbor_key, NV_MAX_PROP_KEY);
                continue;
            }
            
            // Compute NVM3 key
            nvm3_ObjectKey_t nvm_key = NV_KEY(fs->cbor_key, prop->cbor_key);
            
            // Get property data pointer and size
            void *data = get_prop_ptr(fs, prop);
            size_t size = nv_prop_size(prop);
            
            if (size == 0) {
                core_log(APP_LOG_LEVEL_WARNING,
                    "NV: Property '%s.%s' has unknown type %d, skipping\n",
                    fs->name, prop->cbor_name, prop->type);
                continue;
            }
            
            // Write to NVM3, unless it already holds this value: every write
            // is a new object in flash, and a commit follows every gateway write.
            if (record_holds(nvm_key, data, size)) {
                continue;
            }
            status = nvm3_writeData(nvm3_defaultHandle, nvm_key, data, size);
            
            if (status == SL_STATUS_OK) {
                commit_count++;
            } else {
                error_count++;
                overall_status = status;
                core_log(APP_LOG_LEVEL_ERROR,
                    "NV: Failed to commit %s.%s (key=0x%04X): status=0x%04lX\n",
                    fs->name, prop->cbor_name, (unsigned)nvm_key, (unsigned long)status);
            }
        }
    }
    
    // Trigger repack if needed to ensure data is safely stored
    if (nvm3_repackNeeded(nvm3_defaultHandle)) {
        status = nvm3_repack(nvm3_defaultHandle);
        if (status != SL_STATUS_OK) {
            core_log(APP_LOG_LEVEL_WARNING,
                "NV: Repack failed with status 0x%04lX\n", (unsigned long)status);
        }
    }
    
    app_log_level(APP_LOG_LEVEL_DEBUG, 
        "NV: Commit complete - %lu properties written (the rest unchanged), %lu errors\n",
        (unsigned long)commit_count, (unsigned long)error_count);
    
    return overall_status;
}

// Restore one set's NV properties; counts what happened.
static sl_status_t restore_set(const feature_set_t *fs, uint32_t *restored,
                               uint32_t *missing, uint32_t *errors)
{
    sl_status_t overall_status = SL_STATUS_OK;
    if (fs->cbor_key > NV_MAX_FEATURE_KEY || !set_kept(fs)) {
        return SL_STATUS_OK;
    }
    for (size_t j = 0; j < fs->prop_count; j++) {
        const prop_descriptor_t *prop = &fs->props[j];
        if (!PROP_IS_NV(prop->access) || prop->cbor_key > NV_MAX_PROP_KEY) {
            continue;
        }
        nvm3_ObjectKey_t nvm_key = NV_KEY(fs->cbor_key, prop->cbor_key);
        void *data = get_prop_ptr(fs, prop);
        size_t size = nv_prop_size(prop);
        if (size == 0) {
            continue;
        }

        uint32_t obj_type;
        size_t obj_len;
        sl_status_t status = nvm3_getObjectInfo(nvm3_defaultHandle, nvm_key, &obj_type, &obj_len);
        if (status == SL_STATUS_NOT_FOUND) {
            // Key not found - leave property at default value
            (*missing)++;
            app_log_level(APP_LOG_LEVEL_DEBUG,
                "NV: %s.%s (key=0x%04X) not in NVM3, using default\n",
                fs->name, prop->cbor_name, (unsigned)nvm_key);
            continue;
        }
        if (status != SL_STATUS_OK) {
            (*errors)++;
            overall_status = status;
            core_log(APP_LOG_LEVEL_ERROR,
                "NV: Failed to get info for %s.%s (key=0x%04X): status=0x%04lX\n",
                fs->name, prop->cbor_name, (unsigned)nvm_key, (unsigned long)status);
            continue;
        }
        if (obj_type != NVM3_OBJECTTYPE_DATA) {
            (*errors)++;
            core_log(APP_LOG_LEVEL_ERROR,
                "NV: %s.%s (key=0x%04X) is not a data object (type=%lu)\n",
                fs->name, prop->cbor_name, (unsigned)nvm_key, (unsigned long)obj_type);
            continue;
        }
        // A record of another size was written by a different schema of the
        // property (its type or length changed): it is not this value.
        if (obj_len != size) {
            (*missing)++;
            core_log(APP_LOG_LEVEL_WARNING,
                "NV: %s.%s (key=0x%04X) is %zu bytes, not %zu; using default\n",
                fs->name, prop->cbor_name, (unsigned)nvm_key, obj_len, size);
            continue;
        }
        status = nvm3_readData(nvm3_defaultHandle, nvm_key, data, size);
        if (status == SL_STATUS_OK) {
            (*restored)++;
            app_log_level(APP_LOG_LEVEL_DEBUG,
                "NV: Restored %s.%s (key=0x%04X, %zu bytes)\n",
                fs->name, prop->cbor_name, (unsigned)nvm_key, size);
        } else {
            (*errors)++;
            overall_status = status;
            core_log(APP_LOG_LEVEL_ERROR,
                "NV: Failed to restore %s.%s (key=0x%04X): status=0x%04lX\n",
                fs->name, prop->cbor_name, (unsigned)nvm_key, (unsigned long)status);
        }
    }
    return overall_status;
}

sl_status_t restore_nv(void)
{
    sl_status_t overall_status = SL_STATUS_OK;
    uint32_t restored = 0, missing = 0, errors = 0;

    app_log_level(APP_LOG_LEVEL_INFO, "NV: Restoring persistent properties from NVM3\n");
    for (size_t i = 0; i < data_model_set_count(); i++) {
        sl_status_t status = restore_set(data_model_set_at(i), &restored, &missing, &errors);
        if (status != SL_STATUS_OK) {
            overall_status = status;
        }
    }
    app_log_level(APP_LOG_LEVEL_INFO,
        "NV: Restore complete - %lu restored, %lu missing (using defaults), %lu errors\n",
        (unsigned long)restored, (unsigned long)missing, (unsigned long)errors);
    return overall_status;
}

sl_status_t nv_restore_set(const feature_set_t *fs)
{
    uint32_t restored = 0, missing = 0, errors = 0;
    sl_status_t status = restore_set(fs, &restored, &missing, &errors);
    app_log_level(APP_LOG_LEVEL_INFO,
        "NV: %s: %lu restored, %lu at init values, %lu errors\n",
        fs->name, (unsigned long)restored, (unsigned long)missing, (unsigned long)errors);
    return status;
}

uint32_t nv_get_property_count(void)
{
    uint32_t count = 0;

    for (size_t i = 0; i < data_model_set_count(); i++) {
        const feature_set_t *fs = data_model_set_at(i);
        
        for (size_t j = 0; j < fs->prop_count; j++) {
            if (PROP_IS_NV(fs->props[j].access)) {
                count++;
            }
        }
    }
    
    return count;
}
