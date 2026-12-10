// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* Data Model Engine Implementation (data_model.h)
 *
 * The engine is entirely data-driven: adding a property needs only a
 * descriptor, compiled in (features.c) or registered (a schema blob), never
 * a change here.
 */

#include "data_model.h"
#include "core_port.h"
#include "dm_schema.h"
#include "features.h"
#include "rpc_reply.h"
#include <stdio.h>
#include <string.h>
#include <math.h>
#include <stdlib.h>
#include "qcbor/qcbor_spiffy_decode.h"
#include "log_ring.h"

// -----------------------------------------------------------------------------
//                                The set table
// -----------------------------------------------------------------------------

// A present set. A registered set's descriptors, names, values and snapshot
// are one region of the pool: [descriptors][set name, property names][data][snapshot].
typedef struct {
    feature_set_t fs;
    bool compiled;          // features.c's; region is NULL
    bool app_owned;         // registered, or a compiled set taken over (pwr)
    uint32_t hash;          // the schema's (registered sets)
    uint8_t *region;
    size_t region_size;
} dm_set_t;

static dm_set_t s_sets[DM_MAX_SETS];
static size_t s_count;
static size_t s_compiled_count;   // the table's first entries

// Slots are bits of a uint32 (data_model_take_written_mask()).
_Static_assert(DM_MAX_SETS <= 32, "set slots must fit the written mask");

static uint8_t s_pool[DM_POOL_SIZE] __attribute__((aligned(8)));
static size_t s_pool_used;

// -----------------------------------------------------------------------------
//                                Static Variables
// -----------------------------------------------------------------------------

// Flag to track if diff-tracking snapshot is valid (has been updated after a successful response)
static bool g_snapshot_valid = false;

// Per-feature-set mask of property changes that have been SENT to the gateway
// but not yet acknowledged. Bit i corresponds to property index i,
// matching the change masks produced by detect_feature_changes().
//
// Why this exists: the snapshot is folded when a response is *encoded*, so
// without it a response lost in the mesh would erase all record of the
// change — the gateway would keep a stale value forever and neither side
// could tell. Retaining
// the mask means every subsequent get re-sends the unconfirmed properties
// until the gateway echoes back the reportSeq of a response it actually
// decoded, at which point the whole mask is released.
//
// VOLATILE properties are never retained: they are force-read one cycle at a
// time via ondemand_targets, so re-sending them unprompted would defeat the
// point of excluding them from routine reports.
static uint64_t g_unacked[DM_MAX_SETS];

// Slots (bit i: data_model_set_at(i)) of the sets a get/fget has written since
// the gateway protocol last took them (data_model_take_written_mask).
static uint32_t g_written_mask;

// -----------------------------------------------------------------------------
//                          Static Function Declarations
// -----------------------------------------------------------------------------

// Property access helpers
static void* get_prop_ptr(const feature_set_t *fs, const prop_descriptor_t *prop);
static void* get_snapshot_prop_ptr(const feature_set_t *fs, const prop_descriptor_t *prop);

// Property lookup by CBOR key
static const prop_descriptor_t* find_prop_by_key(const feature_set_t *fs, int64_t key);

// CBOR encoding
//
// `encode_full == true` forces full array encoding (fget path or first send).
// `encode_full == false` enables sparse array deltas: when fewer than all
// active elements changed AND the count field is unchanged, an array property
// is emitted as a 2-element CBOR array [bitmask:uint, [values]:array] where
// bit i of bitmask indicates that index i is included in `values`. A full
// array is a homogeneous CBOR array of values (no inner array element), so
// the two shapes are unambiguously distinguishable on the gateway side.
static void encode_property(QCBOREncodeContext *ctx, const feature_set_t *fs, const prop_descriptor_t *prop, bool encode_full);
static void encode_feature_set(QCBOREncodeContext *ctx, const feature_set_t *fs);
static void encode_feature_set_changed(QCBOREncodeContext *ctx, const feature_set_t *fs, uint64_t changed_mask);

// Per-element dirty mask helpers (for sparse array deltas)
static uint32_t get_array_count_from(const feature_set_t *fs, const void *base, const prop_descriptor_t *prop);
static bool array_count_changed(const feature_set_t *fs, const prop_descriptor_t *prop);
static uint32_t compute_array_elem_mask(const feature_set_t *fs, const prop_descriptor_t *prop, uint32_t count);

// CBOR decoding
static int decode_property_from_item(const feature_set_t *fs, const prop_descriptor_t *prop,
                                     const QCBORItem *item, void *data);
static int decode_feature_set_desired(QCBORDecodeContext *ctx, const feature_set_t *fs, size_t slot);

// Guarded groups (data_model.h)
static void guards_begin(size_t slot);
static void *guard_held(size_t slot, size_t prop, int *guard);
static void guard_touch(int guard);
static void guards_end(size_t slot);
static void guards_drop_slot(size_t slot);
static void guards_drop_disarmed(size_t slot);
static void apply_alarm_ack(const feature_set_t *fs);
static void refresh_feat_sets(void);
static bool set_enabled(size_t i);

// Change detection
static bool property_changed(const feature_set_t *fs, const prop_descriptor_t *prop);

// Retention helpers
static uint64_t reportable_prop_mask(const feature_set_t *fs);
static void stamp_report_seq(void);

// Selective snapshot update (only copy properties included in response)
static void update_snapshot_selective(const uint64_t changes[DM_MAX_SETS]);
static uint64_t detect_feature_changes(const feature_set_t *fs);

// Float comparison with deadband
static bool float_changed_with_threshold(float current, float snapshot, float threshold);

// -----------------------------------------------------------------------------
//                          Public Function Definitions
// -----------------------------------------------------------------------------

void data_model_init(void)
{
    core_log(CORE_LOG_INFO, "Initializing data model engine\n");

    // The lock exists before any other task can want it.
    (void)core_dm_lock(UINT32_MAX);
    core_dm_unlock();

    // Initialize the compiled-in feature sets; they are the table's first entries
    features_init();
    size_t compiled_count;
    const feature_set_t *compiled = features_get_all(&compiled_count);
    s_count = 0;
    s_pool_used = 0;
    for (size_t i = 0; i < compiled_count; i++) {
        s_sets[s_count++] = (dm_set_t){ .fs = compiled[i], .compiled = true };
    }
    s_compiled_count = s_count;
    refresh_feat_sets();
    
    // Snapshot will be set to valid on first response
    g_snapshot_valid = false;

    // Nothing has been sent yet, so nothing is awaiting acknowledgment. The
    // first get takes the invalid-snapshot redirect and arms the mask from a
    // full report, which is what makes a reboot resolve to a full resync
    // without any extra boot-counter state.
    memset(g_unacked, 0, sizeof g_unacked);
    
    core_log(CORE_LOG_INFO, "Data model initialized with enabled features: 0x%lx\n",
           (unsigned long)features_get_enabled_mask());
}

int data_model_process_args(QCBORDecodeContext *args_decoder,
                            uint64_t targeted[DM_MAX_SETS])
{
    QCBORItem item;

    if (targeted) {
        memset(targeted, 0, sizeof(uint64_t) * DM_MAX_SETS);
    }

    // Enter the args array
    QCBORDecode_EnterArray(args_decoder, &item);
    uint16_t args_count = item.val.uCount;

    // Empty args array (no desired properties, no targets)
    if (args_count == 0) {
        QCBORDecode_ExitArray(args_decoder);
        return 0;
    }

    // ---- Element 0: desired_properties map ----
    QCBORDecode_EnterMap(args_decoder, &item);
    if (QCBORDecode_GetError(args_decoder) != QCBOR_SUCCESS) {
        core_log(CORE_LOG_ERROR, "ERROR: Failed to enter desired properties map\n");
        // Leave the nesting balanced. QCBOR ignores this while the context is
        // in an error state, so it cannot mask the failure, but it keeps the
        // decoder in a defined shape for any caller that reads on.
        QCBORDecode_ExitArray(args_decoder);
        return -1;
    }

    core_log(CORE_LOG_DEBUG, "Processing desired properties map with %lu entries\n",
           (unsigned long)item.val.uCount);

    // Process each enabled feature set (using integer keys). An enabled set
    // that is not registered is not in the table, so its map is skipped.
    for (size_t i = 0; i < s_count; i++) {
        const feature_set_t *fs = &s_sets[i].fs;

        // Skip disabled features
        if (!set_enabled(i)) {
            continue;
        }

        // Try to enter this feature's map using integer key
        QCBORDecode_EnterMapFromMapN(args_decoder, fs->cbor_key);
        if (QCBORDecode_GetError(args_decoder) == QCBOR_SUCCESS) {
            core_log(CORE_LOG_DEBUG, "Processing %s (key=%d) desired properties\n", fs->name, fs->cbor_key);
            int applied = decode_feature_set_desired(args_decoder, fs, i);
            if (applied < 0) {
                core_log(CORE_LOG_ERROR, "ERROR: Failed to process %s desired properties\n", fs->name);
                return -1;
            }
            if (applied > 0) {
                g_written_mask |= 1UL << i;
                apply_alarm_ack(fs);
            }
            QCBORDecode_ExitMap(args_decoder);
        } else {
            // Reset error if feature map was not found (this is OK)
            QCBORDecode_GetAndResetError(args_decoder);
        }
    }

    // Exit the desired properties map
    QCBORDecode_ExitMap(args_decoder);

    // ---- Element 1 (optional): ondemand_targets map {fkey: [pkey, ...]} ----
    if (args_count >= 2 && targeted != NULL) {
        QCBORDecode_EnterMap(args_decoder, &item);
        if (QCBORDecode_GetError(args_decoder) == QCBOR_SUCCESS) {
            core_log(CORE_LOG_DEBUG, "Processing ondemand_targets map with %lu entries\n",
                   (unsigned long)item.val.uCount);

            for (size_t i = 0; i < s_count; i++) {
                const feature_set_t *fs = &s_sets[i].fs;
                if (!set_enabled(i)) {
                    continue;
                }
                QCBORDecode_EnterArrayFromMapN(args_decoder, fs->cbor_key);
                if (QCBORDecode_GetError(args_decoder) == QCBOR_SUCCESS) {
                    int64_t pkey;
                    while (1) {
                        QCBORDecode_GetInt64(args_decoder, &pkey);
                        if (QCBORDecode_GetError(args_decoder) != QCBOR_SUCCESS) {
                            QCBORDecode_GetAndResetError(args_decoder);
                            break;
                        }
                        // Find the property by cbor_key and use its array index
                        // for the bit position — change masks use array index, not cbor_key.
                        const prop_descriptor_t *p = find_prop_by_key(fs, pkey);
                        if (p != NULL) {
                            size_t prop_idx = (size_t)(p - fs->props);
                            targeted[i] |= (1ULL << prop_idx);
                        }
                    }
                    QCBORDecode_ExitArray(args_decoder);
                } else {
                    QCBORDecode_GetAndResetError(args_decoder);
                }
            }
            QCBORDecode_ExitMap(args_decoder);
        } else {
            // Forward-compat: ignore non-map element 1
            QCBORDecode_GetAndResetError(args_decoder);
        }
    }

    // ---- Element 2 (optional): ack sequence ----
    // The gateway echoes back the reportSeq of the last response it decoded
    // successfully. Matching our current counter means that response landed,
    // so everything we were holding for re-delivery can be released.
    //
    // GET PATH ONLY. The `targeted != NULL` guard is load-bearing, not
    // decorative: fget calls this function with targeted == NULL and has no
    // third-element contract, so reading positionally there would
    // misinterpret whatever an future/older gateway happened to send.
    //
    // A CBOR `null` here means "nothing decoded yet" — the gateway has no seq
    // to echo. It cannot use 0 for that, because 0 is a live sequence value
    // the counter reaches on every 16-bit wrap. Anything that is not a
    // non-negative integer is treated the same way: no ack, no error.
    if (args_count >= 3 && targeted != NULL) {
        QCBORItem ack_item;
        QCBORDecode_VGetNextConsume(args_decoder, &ack_item);
        if (QCBORDecode_GetError(args_decoder) != QCBOR_SUCCESS) {
            QCBORDecode_GetAndResetError(args_decoder);
        } else {
            bool have_ack = false;
            uint64_t ack_seq = 0;
            if (ack_item.uDataType == QCBOR_TYPE_INT64 && ack_item.val.int64 >= 0) {
                ack_seq = (uint64_t)ack_item.val.int64;
                have_ack = true;
            } else if (ack_item.uDataType == QCBOR_TYPE_UINT64) {
                ack_seq = ack_item.val.uint64;
                have_ack = true;
            }
            if (have_ack) {
                uint16_t current_seq = features_get_node()->reportSeq;
                if (ack_seq == (uint64_t)current_seq) {
                    core_log(CORE_LOG_DEBUG,
                             "Gateway acked report seq %u, releasing retained changes\n",
                             (unsigned)current_seq);
                    memset(g_unacked, 0, sizeof g_unacked);
                } else {
                    // Stale ack (an older response landed late, or a response
                    // we sent since was lost). Keep holding — a mismatch is
                    // exactly the case this mechanism exists for.
                    core_log(CORE_LOG_DEBUG,
                             "Ignoring stale ack seq %llu (current %u)\n",
                             (unsigned long long)ack_seq, (unsigned)current_seq);
                }
            }
        }
    }

    // Exit the args array (any unconsumed elements are skipped)
    QCBORDecode_ExitArray(args_decoder);

    return 0;
}

/* Full-report builder.
 *
 * stamp_seq: false when the caller has already stamped a sequence for this
 * poll. Only the overflow redirect does that — it starts down the diff path,
 * stamps, then discovers the diff will not fit. Stamping again there would
 * advance the counter twice for one response and break the gateway-visible
 * invariant that the sequence increments by exactly one per report.
 *
 */
static rpc_reply_t build_fget_reply_internal(UsefulBuf buffer, bool stamp_seq)
{
    QCBOREncodeContext encode_ctx;
    UsefulBufC encoded_cbor;
    QCBORError cbor_error;

    core_log(CORE_LOG_DEBUG, "Building fget response with complete current state\n");

    QCBOREncode_Init(&encode_ctx, buffer);

    // Stamp a fresh sequence before anything is encoded, so this full report
    // carries its own identity. Without it two consecutive fgets would share a
    // sequence number and an ack for the first would wrongly release what the
    // second is still holding — reachable on the boot path, where an invalid
    // snapshot redirects a plain get straight into this builder.
    if (stamp_seq) {
        stamp_report_seq();
    }

    // Start the root map for the response
    QCBOREncode_OpenMap(&encode_ctx);
    
    // Encode each enabled feature set (using integer keys for efficiency)
    for (size_t i = 0; i < s_count; i++) {
        const feature_set_t *fs = &s_sets[i].fs;
        
        if (set_enabled(i)) {
            core_log(CORE_LOG_DEBUG, "Encoding feature set '%s' (key=%d)\n", fs->name, fs->cbor_key);
            QCBOREncode_OpenMapInMapN(&encode_ctx, fs->cbor_key);
            encode_feature_set(&encode_ctx, fs);
            QCBOREncode_CloseMap(&encode_ctx);
        }
    }
    
    // Close the root map
    QCBOREncode_CloseMap(&encode_ctx);
    
    // Finish encoding and get the result
    cbor_error = QCBOREncode_Finish(&encode_ctx, &encoded_cbor);
    if (cbor_error != QCBOR_SUCCESS) {
        core_log(CORE_LOG_ERROR, "ERROR: CBOR encoding failed (error: %d)\n", cbor_error);
        return rpc_reply_cbor_string(buffer, RPC_CODE_INTERNAL_ERROR, "CBOR encoding error");
    }

    core_log(CORE_LOG_DEBUG, "fget response encoded: %zu bytes\n", encoded_cbor.len);
    
    // The encode succeeded, so the report is committed here. Whether the
    // datagram then reaches the gateway is not this layer's business: the
    // unacked mask below is exactly what covers a reply lost after this point.

    // Update snapshot to current state after successful encoding
    data_model_update_snapshot();

    // A full report is unconfirmed until the gateway acks it, so arm every
    // reportable bit. If this response is lost, the next get re-delivers
    // the same content instead of trusting a snapshot the gateway never saw.
    for (size_t i = 0; i < s_count; i++) {
        const feature_set_t *fs = &s_sets[i].fs;
        g_unacked[i] = set_enabled(i) ? reportable_prop_mask(fs) : 0;
    }

    rpc_reply_t reply = { .code = RPC_CODE_CONTENT, .body = encoded_cbor };
    return reply;
}

rpc_reply_t data_model_build_fget_reply(UsefulBuf buffer)
{
    return build_fget_reply_internal(buffer, true);
}

rpc_reply_t data_model_build_get_reply(UsefulBuf buffer,
                                       const uint64_t targeted[DM_MAX_SETS])
{
    QCBOREncodeContext encode_ctx;
    UsefulBufC encoded_cbor;
    QCBORError cbor_error;

    // If snapshot is not valid, return full state like fget.
    // (Targets are moot here — fget already returns every prop at full precision.)
    if (!g_snapshot_valid) {
        core_log(CORE_LOG_INFO, "Snapshot not valid, redirecting to fget\n");
        return data_model_build_fget_reply(buffer);
    }

    // Stamp the report sequence here — after the invalid-snapshot redirect
    // above (the fget builder stamps its own, and doing it before the redirect
    // would double-increment on every boot) and after data_model_process_args
    // has already compared the gateway's ack against the previous value. It
    // must land before change detection runs, because that is what makes
    // reportSeq self-dirtying: it shows up as a changed property and therefore
    // rides along in every diff, giving the gateway something to echo.
    stamp_report_seq();

    // Detect changes in all enabled feature sets, strip VOLATILE-prop bits
    // (those never auto-report), then OR in any ondemand-targeted props so
    // they get force-reported regardless of deadband and VOLATILE status.
    bool any_changes = false;
    uint64_t changes[DM_MAX_SETS] = {0};
    uint64_t pending[DM_MAX_SETS] = {0};

    for (size_t i = 0; i < s_count; i++) {
        const feature_set_t *fs = &s_sets[i].fs;
        if (set_enabled(i)) {
            changes[i] = detect_feature_changes(fs) & ~fs->volatile_prop_mask;
            if (targeted) {
                changes[i] |= targeted[i];
            }
            // What actually goes on the wire is this poll's changes plus
            // everything still unconfirmed from earlier polls.
            pending[i] = changes[i] | g_unacked[i];
            if (pending[i] != 0) {
                any_changes = true;
            }
        }
    }

    // Initialize CBOR encoder
    QCBOREncode_Init(&encode_ctx, buffer);
    QCBOREncode_OpenMap(&encode_ctx);
    
    if (!any_changes) {
        core_log(CORE_LOG_DEBUG, "No changes detected, returning empty response\n");
        // Empty map will be encoded
    } else {
        // Encode changed + still-unacknowledged properties for each feature set
        for (size_t i = 0; i < s_count; i++) {
            const feature_set_t *fs = &s_sets[i].fs;
            if (set_enabled(i) && pending[i] != 0) {
                core_log(CORE_LOG_DEBUG, "Pending in %s (key=%d): 0x%016llx (new 0x%016llx)\n",
                         fs->name, fs->cbor_key,
                         (unsigned long long)pending[i], (unsigned long long)changes[i]);
                QCBOREncode_OpenMapInMapN(&encode_ctx, fs->cbor_key);
                encode_feature_set_changed(&encode_ctx, fs, pending[i]);
                QCBOREncode_CloseMap(&encode_ctx);
            }
        }
    }
    
    // Close the root map
    QCBOREncode_CloseMap(&encode_ctx);
    
    // Finish encoding and get the result
    cbor_error = QCBOREncode_Finish(&encode_ctx, &encoded_cbor);
    if (cbor_error == QCBOR_ERR_BUFFER_TOO_SMALL) {
        // The diff outgrew the response buffer. Retention makes this
        // reachable: an outage lets the unacked mask
        // accumulate until what is owed no longer fits in one packet.
        //
        // Answering with an error would strand the node — the same diff is
        // still owed next poll, and it will not have shrunk. Send the complete
        // state instead. A full report supersedes every retained change, so it
        // both fits the wire and settles the debt.
        core_log(CORE_LOG_WARNING,
                      "Diff exceeded response buffer, redirecting to full report\n");

        // Note what this deliberately does NOT do: invalidate the snapshot.
        // The full-report builder never consults g_snapshot_valid — it is
        // called directly here — and it re-validates the snapshot itself when
        // it succeeds. So invalidating first would be a no-op on success and a
        // liability on failure, leaving every later poll to take the
        // invalid-snapshot redirect into the same builder that just failed.
        // Leaving the snapshot alone means a failed redirect degrades to the
        // error this path returned before the redirect existed, with the
        // node's diff machinery intact.
        return build_fget_reply_internal(buffer, false);
    }
    if (cbor_error != QCBOR_SUCCESS) {
        core_log(CORE_LOG_ERROR, "ERROR: CBOR encoding failed (error: %d)\n", cbor_error);
        return rpc_reply_cbor_string(buffer, RPC_CODE_INTERNAL_ERROR, "CBOR encoding error");
    }

    core_log(CORE_LOG_DEBUG, "get response encoded: %zu bytes\n", encoded_cbor.len);
    
    // The encode succeeded, so this poll's report is committed. A reply lost
    // after this point is covered by the unacked mask set below: the next get
    // re-sends everything the gateway has not confirmed.

    // Only update snapshot for properties that were actually reported.
    // This preserves the baseline for properties still within their deadband,
    // so the deadband is measured from the last *reported* value, not the
    // last polled value.
    //
    // Fold the *detected* mask, not the pending one: re-sent properties
    // were already folded when they were first detected, and their current
    // value is what we just re-sent, so nothing about their baseline moved.
    update_snapshot_selective(changes);

    // Everything just sent is now awaiting acknowledgment. VOLATILE props
    // are excluded: a force-targeted volatile property is delivered once,
    // never retained for re-delivery.
    for (size_t i = 0; i < s_count; i++) {
        const feature_set_t *fs = &s_sets[i].fs;
        g_unacked[i] = pending[i] & ~fs->volatile_prop_mask;
    }

    rpc_reply_t reply = { .code = RPC_CODE_CONTENT, .body = encoded_cbor };
    return reply;
}

void data_model_update_snapshot(void)
{
    for (size_t i = 0; i < s_count; i++) {
        const feature_set_t *fs = &s_sets[i].fs;
        memcpy(fs->snapshot, fs->data, fs->data_size);
    }
    
    g_snapshot_valid = true;
}

uint32_t data_model_take_written_mask(void)
{
    uint32_t written = g_written_mask;
    g_written_mask = 0;
    return written;
}

void data_model_invalidate_snapshot(void)
{
    g_snapshot_valid = false;
    core_log(CORE_LOG_INFO, "Snapshot invalidated (will force full fget on next get)\n");
}

bool data_model_has_changes(void)
{
    if (!g_snapshot_valid) {
        return true;
    }
    
    for (size_t i = 0; i < s_count; i++) {
        const feature_set_t *fs = &s_sets[i].fs;
        if (set_enabled(i) && detect_feature_changes(fs) != 0) {
            return true;
        }
    }
    
    return false;
}

// -----------------------------------------------------------------------------
//                          Static Function Definitions
// -----------------------------------------------------------------------------

static void* get_prop_ptr(const feature_set_t *fs, const prop_descriptor_t *prop)
{
    return (uint8_t *)fs->data + prop->offset;
}

static void* get_snapshot_prop_ptr(const feature_set_t *fs, const prop_descriptor_t *prop)
{
    return (uint8_t *)fs->snapshot + prop->offset;
}

// Look up property descriptor by CBOR key
// Returns NULL if key not found
static const prop_descriptor_t* find_prop_by_key(const feature_set_t *fs, int64_t key)
{
    for (size_t i = 0; i < fs->prop_count; i++) {
        if (fs->props[i].cbor_key == key) {
            return &fs->props[i];
        }
    }
    return NULL;
}

static bool float_changed_with_threshold(float current, float snapshot, float threshold)
{
    // Handle NaN comparison
    if (isnan(current) && isnan(snapshot)) return false;
    if (isnan(current) || isnan(snapshot)) return true;
    return fabsf(current - snapshot) > threshold;
}

static float get_deadband_threshold(change_detect_t change_detect)
{
    switch (change_detect) {
        case CHANGE_DEADBAND_DEFAULT:
            return FLOAT_DEADBAND_DEFAULT;
        case CHANGE_DEADBAND_1_0:
            return FLOAT_DEADBAND_TEMP;
        default:
            return 0.0f;
    }
}

static bool property_changed(const feature_set_t *fs, const prop_descriptor_t *prop)
{
    void *current = get_prop_ptr(fs, prop);
    void *snapshot = get_snapshot_prop_ptr(fs, prop);
    float threshold = get_deadband_threshold(prop->change_detect);
    
    switch (prop->type) {
        case PROP_TYPE_BOOL:
            return *(bool *)current != *(bool *)snapshot;
            
        case PROP_TYPE_UINT8:
            return *(uint8_t *)current != *(uint8_t *)snapshot;
            
        case PROP_TYPE_UINT16:
            return *(uint16_t *)current != *(uint16_t *)snapshot;
            
        case PROP_TYPE_UINT32:
            return *(uint32_t *)current != *(uint32_t *)snapshot;
            
        case PROP_TYPE_INT32:
            return *(int32_t *)current != *(int32_t *)snapshot;
            
        case PROP_TYPE_UINT64:
            return *(uint64_t *)current != *(uint64_t *)snapshot;
            
        case PROP_TYPE_INT64:
            return *(int64_t *)current != *(int64_t *)snapshot;
            
        case PROP_TYPE_FLOAT:
            return float_changed_with_threshold(*(float *)current, *(float *)snapshot, threshold);
            
        case PROP_TYPE_FLOAT_ARRAY: {
            float *curr_arr = (float *)current;
            float *snap_arr = (float *)snapshot;

            // Active count from the count field, or the fixed length when the
            // array has none (count_offset 0) — the same rule the encoder uses,
            // so detection never judges a different span than it reports.
            uint32_t curr_count = get_array_count_from(fs, fs->data, prop);
            uint32_t snap_count = get_array_count_from(fs, fs->snapshot, prop);
            uint32_t max_count = curr_count > snap_count ? curr_count : snap_count;

            for (uint32_t i = 0; i < max_count; i++) {
                if (float_changed_with_threshold(curr_arr[i], snap_arr[i], threshold)) {
                    return true;
                }
            }
            return false;
        }

        case PROP_TYPE_UINT8_ARRAY: {
            uint8_t *curr_arr = (uint8_t *)current;
            uint8_t *snap_arr = (uint8_t *)snapshot;

            // Active count, or the fixed length when there is no count field.
            // Reading count_offset 0 unguarded would take the struct's first
            // field as the count: for node.featSets that is ledA1, so a
            // changed declaration would go unreported.
            uint32_t curr_count = get_array_count_from(fs, fs->data, prop);
            uint32_t snap_count = get_array_count_from(fs, fs->snapshot, prop);
            uint32_t max_count = curr_count > snap_count ? curr_count : snap_count;

            for (uint32_t i = 0; i < max_count; i++) {
                if (curr_arr[i] != snap_arr[i]) {
                    return true;
                }
            }
            return false;
        }

        case PROP_TYPE_UINT64_ARRAY: {
            uint64_t *curr_arr = (uint64_t *)current;
            uint64_t *snap_arr = (uint64_t *)snapshot;

            uint32_t curr_count = get_array_count_from(fs, fs->data, prop);
            uint32_t snap_count = get_array_count_from(fs, fs->snapshot, prop);
            uint32_t max_count = curr_count > snap_count ? curr_count : snap_count;

            for (uint32_t i = 0; i < max_count; i++) {
                if (curr_arr[i] != snap_arr[i]) {
                    return true;
                }
            }
            return false;
        }

        case PROP_TYPE_BYTE_STRING: {
            uint32_t curr_count = get_array_count_from(fs, fs->data, prop);
            uint32_t snap_count = get_array_count_from(fs, fs->snapshot, prop);
            if (curr_count != snap_count) return true;
            return memcmp(current, snapshot, curr_count) != 0;
        }

        case PROP_TYPE_TEXT:
            return strncmp((const char *)current, (const char *)snapshot, prop->array_count) != 0;

        default:
            return false;
    }
}

// Bits for every property this feature set can emit in a routine report:
// readable and not VOLATILE. Used to arm the retention mask after a full
// report, and it deliberately mirrors what encode_feature_set() emits on the
// fget path — if the two ever diverge, the node would either retain a property
// it cannot send (a permanently unacked bit) or fail to retain one it did.
static uint64_t reportable_prop_mask(const feature_set_t *fs)
{
    uint64_t mask = 0;

    for (size_t i = 0; i < fs->prop_count; i++) {
        if (fs->props[i].access & PROP_ACCESS_READ) {
            mask |= (1ULL << i);
        }
    }

    return mask & ~fs->volatile_prop_mask;
}

// Advance the report sequence carried in every response. uint16
// wraps on its own at 0xFFFF, roughly every 3.8 days at a 5 s poll; the
// gateway only ever compares for equality, so the wrap needs no special
// handling and 0 is an ordinary value along the way.
static void stamp_report_seq(void)
{
    features_get_node()->reportSeq++;
}

static uint64_t detect_feature_changes(const feature_set_t *fs)
{
    uint64_t changes = 0;

    for (size_t i = 0; i < fs->prop_count; i++) {
        const prop_descriptor_t *prop = &fs->props[i];
        if (property_changed(fs, prop)) {
            changes |= (1ULL << i);  // Change bit derived from property index
        }
    }

    return changes;
}

// The width of an array's count property, in bytes; 0 when it has none.
// A count is read at its own property's width, never at one fixed by the
// array's type: a uint8 count (tagctl.tag_count) read as a uint32 would take
// in the fields after it.
static size_t count_width(const feature_set_t *fs, const prop_descriptor_t *prop)
{
    if (prop->count_offset == 0) {
        return 0;
    }
    for (size_t i = 0; i < fs->prop_count; i++) {
        const prop_descriptor_t *c = &fs->props[i];
        if (c->offset == prop->count_offset) {
            switch (c->type) {
                case PROP_TYPE_UINT8:  return sizeof(uint8_t);
                case PROP_TYPE_UINT16: return sizeof(uint16_t);
                case PROP_TYPE_UINT32: return sizeof(uint32_t);
                default:               return 0;
            }
        }
    }
    return 0;
}

// Read the active element count for an array property out of `base`
// (either fs->data or fs->snapshot), clamped to its capacity. Returns
// prop->array_count if there is no count field.
static uint32_t get_array_count_from(const feature_set_t *fs, const void *base, const prop_descriptor_t *prop)
{
    const uint8_t *p = (const uint8_t *)base + prop->count_offset;
    uint32_t count;
    switch (count_width(fs, prop)) {
        case sizeof(uint8_t):  count = *p; break;
        case sizeof(uint16_t): count = *(const uint16_t *)p; break;
        case sizeof(uint32_t): count = *(const uint32_t *)p; break;
        default:               return prop->array_count;
    }
    if (count > prop->array_count) count = prop->array_count;
    return count;
}

static void set_array_count_in(const feature_set_t *fs, void *base, const prop_descriptor_t *prop, uint32_t count)
{
    uint8_t *p = (uint8_t *)base + prop->count_offset;
    switch (count_width(fs, prop)) {
        case sizeof(uint8_t):  *p = (uint8_t)count; break;
        case sizeof(uint16_t): *(uint16_t *)p = (uint16_t)count; break;
        case sizeof(uint32_t): *(uint32_t *)p = count; break;
        default:               break;
    }
}

static bool array_count_changed(const feature_set_t *fs, const prop_descriptor_t *prop)
{
    return get_array_count_from(fs, fs->data, prop) != get_array_count_from(fs, fs->snapshot, prop);
}

// Build a per-element bitmask for `count` elements: bit i set if index i
// differs from the snapshot. Limited to 32 elements (largest array today is
// 20). If `count > 32`, the upper indices are conservatively force-marked
// and the caller should fall back to full encoding.
static uint32_t compute_array_elem_mask(const feature_set_t *fs, const prop_descriptor_t *prop, uint32_t count)
{
    if (count > 32) return 0xFFFFFFFFu;

    const uint8_t *curr = (const uint8_t *)fs->data + prop->offset;
    const uint8_t *snap = (const uint8_t *)fs->snapshot + prop->offset;
    uint32_t mask = 0;

    switch (prop->type) {
        case PROP_TYPE_FLOAT_ARRAY: {
            const float *c = (const float *)curr;
            const float *s = (const float *)snap;
            float threshold = get_deadband_threshold(prop->change_detect);
            for (uint32_t i = 0; i < count; i++) {
                if (float_changed_with_threshold(c[i], s[i], threshold)) {
                    mask |= (1U << i);
                }
            }
            break;
        }
        case PROP_TYPE_UINT8_ARRAY: {
            for (uint32_t i = 0; i < count; i++) {
                if (curr[i] != snap[i]) mask |= (1U << i);
            }
            break;
        }
        case PROP_TYPE_UINT64_ARRAY: {
            const uint64_t *c = (const uint64_t *)curr;
            const uint64_t *s = (const uint64_t *)snap;
            for (uint32_t i = 0; i < count; i++) {
                if (c[i] != s[i]) mask |= (1U << i);
            }
            break;
        }
        default:
            break;
    }
    return mask;
}

// Update snapshot only for properties that were included in the get response.
// Properties within their deadband keep the old snapshot baseline so the
// deadband is always measured from the last reported value.
static void update_snapshot_selective(const uint64_t changes[DM_MAX_SETS])
{
    for (size_t i = 0; i < s_count; i++) {
        const feature_set_t *fs = &s_sets[i].fs;
        if (changes[i] == 0) continue;

        for (size_t j = 0; j < fs->prop_count; j++) {
            if (changes[i] & (1ULL << j)) {
                const prop_descriptor_t *prop = &fs->props[j];
                size_t sz = data_model_value_size(prop);
                if (sz > 0) {
                    memcpy((uint8_t *)fs->snapshot + prop->offset,
                           (uint8_t *)fs->data + prop->offset,
                           sz);
                }
                // Also snapshot the count field for array types
                size_t cnt_sz = count_width(fs, prop);
                if (cnt_sz != 0) {
                    memcpy((uint8_t *)fs->snapshot + prop->count_offset,
                           (uint8_t *)fs->data + prop->count_offset,
                           cnt_sz);
                }
            }
        }
    }

    g_snapshot_valid = true;
}

// Emit a sparse array delta as [bitmask:uint, [values]:array]. `count` is the
// active element count; only indices < count and within `mask` are included.
// `popcount` is the number of set bits in `mask` (precomputed by caller).
static void encode_sparse_float_array(QCBOREncodeContext *ctx, int64_t key,
                                      const float *arr, uint32_t mask, uint32_t count)
{
    QCBOREncode_OpenArrayInMapN(ctx, key);
    QCBOREncode_AddUInt64(ctx, mask);
    QCBOREncode_OpenArray(ctx);
    for (uint32_t i = 0; i < count; i++) {
        if (mask & (1U << i)) QCBOREncode_AddFloat(ctx, arr[i]);
    }
    QCBOREncode_CloseArray(ctx);
    QCBOREncode_CloseArray(ctx);
}

static void encode_sparse_uint_array(QCBOREncodeContext *ctx, int64_t key,
                                     const void *arr, prop_type_t type,
                                     uint32_t mask, uint32_t count)
{
    QCBOREncode_OpenArrayInMapN(ctx, key);
    QCBOREncode_AddUInt64(ctx, mask);
    QCBOREncode_OpenArray(ctx);
    for (uint32_t i = 0; i < count; i++) {
        if (!(mask & (1U << i))) continue;
        if (type == PROP_TYPE_UINT8_ARRAY) {
            QCBOREncode_AddUInt64(ctx, ((const uint8_t *)arr)[i]);
        } else { // PROP_TYPE_UINT64_ARRAY
            QCBOREncode_AddUInt64(ctx, ((const uint64_t *)arr)[i]);
        }
    }
    QCBOREncode_CloseArray(ctx);
    QCBOREncode_CloseArray(ctx);
}

static void encode_property(QCBOREncodeContext *ctx, const feature_set_t *fs, const prop_descriptor_t *prop, bool encode_full)
{
    void *data = get_prop_ptr(fs, prop);
    int64_t key = prop->cbor_key;

    switch (prop->type) {
        case PROP_TYPE_BOOL:
            QCBOREncode_AddBoolToMapN(ctx, key, *(bool *)data);
            break;

        case PROP_TYPE_UINT8:
            QCBOREncode_AddUInt64ToMapN(ctx, key, *(uint8_t *)data);
            break;

        case PROP_TYPE_UINT16:
            QCBOREncode_AddUInt64ToMapN(ctx, key, *(uint16_t *)data);
            break;

        case PROP_TYPE_UINT32:
            QCBOREncode_AddUInt64ToMapN(ctx, key, *(uint32_t *)data);
            break;

        case PROP_TYPE_INT32:
            QCBOREncode_AddInt64ToMapN(ctx, key, *(int32_t *)data);
            break;

        case PROP_TYPE_UINT64:
            QCBOREncode_AddUInt64ToMapN(ctx, key, *(uint64_t *)data);
            break;

        case PROP_TYPE_INT64:
            QCBOREncode_AddInt64ToMapN(ctx, key, *(int64_t *)data);
            break;

        case PROP_TYPE_FLOAT:
            QCBOREncode_AddFloatToMapN(ctx, key, *(float *)data);
            break;

        case PROP_TYPE_FLOAT_ARRAY: {
            const float *arr = (const float *)data;
            uint32_t count = get_array_count_from(fs, fs->data, prop);

            // Pick sparse iff differential mode AND count stable AND not all
            // active elements changed. The all-elements-changed case folds
            // into the full path because sparse adds bitmask overhead.
            uint32_t mask = 0;
            uint32_t full_mask = (count >= 32) ? 0xFFFFFFFFu : ((1U << count) - 1U);
            bool use_sparse = false;
            if (!encode_full && count > 0 && count <= 32 && !array_count_changed(fs, prop)) {
                mask = compute_array_elem_mask(fs, prop, count);
                use_sparse = (mask != 0) && (mask != full_mask);
            }

            if (use_sparse) {
                encode_sparse_float_array(ctx, key, arr, mask, count);
            } else {
                QCBOREncode_OpenArrayInMapN(ctx, key);
                for (uint32_t i = 0; i < count; i++) {
                    QCBOREncode_AddFloat(ctx, arr[i]);
                }
                QCBOREncode_CloseArray(ctx);
            }
            break;
        }

        case PROP_TYPE_UINT8_ARRAY:
        case PROP_TYPE_UINT64_ARRAY: {
            uint32_t count = get_array_count_from(fs, fs->data, prop);

            uint32_t mask = 0;
            uint32_t full_mask = (count >= 32) ? 0xFFFFFFFFu : ((1U << count) - 1U);
            bool use_sparse = false;
            if (!encode_full && count > 0 && count <= 32 && !array_count_changed(fs, prop)) {
                mask = compute_array_elem_mask(fs, prop, count);
                use_sparse = (mask != 0) && (mask != full_mask);
            }

            if (use_sparse) {
                encode_sparse_uint_array(ctx, key, data, prop->type, mask, count);
            } else {
                QCBOREncode_OpenArrayInMapN(ctx, key);
                for (uint32_t i = 0; i < count; i++) {
                    if (prop->type == PROP_TYPE_UINT8_ARRAY) {
                        QCBOREncode_AddUInt64(ctx, ((const uint8_t *)data)[i]);
                    } else {
                        QCBOREncode_AddUInt64(ctx, ((const uint64_t *)data)[i]);
                    }
                }
                QCBOREncode_CloseArray(ctx);
            }
            break;
        }

        case PROP_TYPE_BYTE_STRING: {
            // Always emit the whole active length as a single CBOR byte string
            // (major type 2). No sparse-delta encoding — byte strings are
            // monolithic on the wire by design, so encode_full is moot here.
            uint32_t count = get_array_count_from(fs, fs->data, prop);
            UsefulBufC bytes = { .ptr = data, .len = count };
            QCBOREncode_AddBytesToMapN(ctx, key, bytes);
            break;
        }

        case PROP_TYPE_TEXT: {
            // A text string up to its NUL, never past the buffer.
            const char *end = memchr(data, '\0', prop->array_count);
            UsefulBufC text = { .ptr = data, .len = end ? (size_t)(end - (const char *)data) : prop->array_count };
            QCBOREncode_AddTextToMapN(ctx, key, text);
            break;
        }

        default:
            break;
    }
}

static void encode_feature_set(QCBOREncodeContext *ctx, const feature_set_t *fs)
{
    for (size_t i = 0; i < fs->prop_count; i++) {
        const prop_descriptor_t *prop = &fs->props[i];
        // Only encode readable, non-volatile properties; VOLATILE props are
        // excluded from fget — gateway force-fetches them via ondemand_targets.
        if ((prop->access & PROP_ACCESS_READ) && !(prop->access & PROP_ACCESS_VOLATILE)) {
            encode_property(ctx, fs, prop, /*encode_full=*/true);
        }
    }
}

static void encode_feature_set_changed(QCBOREncodeContext *ctx, const feature_set_t *fs, uint64_t changed_mask)
{
    for (size_t i = 0; i < fs->prop_count; i++) {
        const prop_descriptor_t *prop = &fs->props[i];
        // Only encode readable properties that have changed; differential
        // path lets array properties take the sparse-delta shortcut.
        if ((prop->access & PROP_ACCESS_READ) && (changed_mask & (1ULL << i))) {
            encode_property(ctx, fs, prop, /*encode_full=*/false);
        }
    }
}

// Decode a property value from a QCBORItem (already retrieved from map) into
// @p data: the live value, or a guarded group's held candidate.
static int decode_property_from_item(const feature_set_t *fs, const prop_descriptor_t *prop,
                                     const QCBORItem *item, void *data)
{
    switch (prop->type) {
        case PROP_TYPE_BOOL:
            if (item->uDataType == QCBOR_TYPE_TRUE) {
                *(bool *)data = true;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = true\n", prop->cbor_name, prop->cbor_key);
                return 1;
            } else if (item->uDataType == QCBOR_TYPE_FALSE) {
                *(bool *)data = false;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = false\n", prop->cbor_name, prop->cbor_key);
                return 1;
            }
            break;
            
        case PROP_TYPE_UINT8:
            if (item->uDataType == QCBOR_TYPE_INT64 && item->val.int64 >= 0 && item->val.int64 <= 255) {
                *(uint8_t *)data = (uint8_t)item->val.int64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %u\n", prop->cbor_name, prop->cbor_key, (unsigned)item->val.int64);
                return 1;
            } else if (item->uDataType == QCBOR_TYPE_UINT64 && item->val.uint64 <= 255) {
                *(uint8_t *)data = (uint8_t)item->val.uint64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %u\n", prop->cbor_name, prop->cbor_key, (unsigned)item->val.uint64);
                return 1;
            }
            break;
            
        case PROP_TYPE_UINT16:
            if (item->uDataType == QCBOR_TYPE_INT64 && item->val.int64 >= 0 && item->val.int64 <= 65535) {
                *(uint16_t *)data = (uint16_t)item->val.int64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %u\n", prop->cbor_name, prop->cbor_key, (unsigned)item->val.int64);
                return 1;
            } else if (item->uDataType == QCBOR_TYPE_UINT64 && item->val.uint64 <= 65535) {
                *(uint16_t *)data = (uint16_t)item->val.uint64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %u\n", prop->cbor_name, prop->cbor_key, (unsigned)item->val.uint64);
                return 1;
            }
            break;
            
        case PROP_TYPE_UINT32:
            if (item->uDataType == QCBOR_TYPE_INT64 && item->val.int64 >= 0) {
                *(uint32_t *)data = (uint32_t)item->val.int64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %lu\n", prop->cbor_name, prop->cbor_key, (unsigned long)item->val.int64);
                return 1;
            } else if (item->uDataType == QCBOR_TYPE_UINT64) {
                *(uint32_t *)data = (uint32_t)item->val.uint64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %lu\n", prop->cbor_name, prop->cbor_key, (unsigned long)item->val.uint64);
                return 1;
            }
            break;
            
        case PROP_TYPE_INT32:
            if (item->uDataType == QCBOR_TYPE_INT64) {
                *(int32_t *)data = (int32_t)item->val.int64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %ld\n", prop->cbor_name, prop->cbor_key, (long)item->val.int64);
                return 1;
            } else if (item->uDataType == QCBOR_TYPE_UINT64) {
                *(int32_t *)data = (int32_t)item->val.uint64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %ld\n", prop->cbor_name, prop->cbor_key, (long)item->val.uint64);
                return 1;
            }
            break;
            
        case PROP_TYPE_UINT64:
            if (item->uDataType == QCBOR_TYPE_INT64 && item->val.int64 >= 0) {
                *(uint64_t *)data = (uint64_t)item->val.int64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = 0x%016llx\n", prop->cbor_name, prop->cbor_key, (unsigned long long)item->val.int64);
                return 1;
            } else if (item->uDataType == QCBOR_TYPE_UINT64) {
                *(uint64_t *)data = item->val.uint64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = 0x%016llx\n", prop->cbor_name, prop->cbor_key, (unsigned long long)item->val.uint64);
                return 1;
            }
            break;
            
        case PROP_TYPE_INT64:
            if (item->uDataType == QCBOR_TYPE_INT64) {
                *(int64_t *)data = item->val.int64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %lld\n", prop->cbor_name, prop->cbor_key, (long long)item->val.int64);
                return 1;
            } else if (item->uDataType == QCBOR_TYPE_UINT64) {
                *(int64_t *)data = (int64_t)item->val.uint64;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %lld\n", prop->cbor_name, prop->cbor_key, (long long)item->val.uint64);
                return 1;
            }
            break;
            
        case PROP_TYPE_FLOAT:
            if (item->uDataType == QCBOR_TYPE_DOUBLE) {
                *(float *)data = (float)item->val.dfnum;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %f\n", prop->cbor_name, prop->cbor_key, item->val.dfnum);
                return 1;
            } else if (item->uDataType == QCBOR_TYPE_FLOAT) {
                *(float *)data = item->val.fnum;
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = %f\n", prop->cbor_name, prop->cbor_key, (double)item->val.fnum);
                return 1;
            }
            break;
            
        case PROP_TYPE_FLOAT_ARRAY:
            // Array decoding from gateway is not currently supported
            break;

        case PROP_TYPE_UINT8_ARRAY:
            // Decode CBOR array into uint8_t elements
            if (item->uDataType == QCBOR_TYPE_ARRAY) {
                // Note: array decoding requires walking the sub-items
                // For now not supported via the item-based decoder
            }
            break;

        case PROP_TYPE_UINT64_ARRAY:
            // Array decoding from gateway is not currently supported
            break;

        case PROP_TYPE_BYTE_STRING:
            if (item->uDataType == QCBOR_TYPE_BYTE_STRING) {
                size_t incoming = item->val.string.len;
                if (incoming > prop->array_count) {
                    core_log(CORE_LOG_WARNING,
                        "BYTE_STRING %s (key=%d): %zu B exceeds max %u\n",
                        prop->cbor_name, prop->cbor_key,
                        incoming, (unsigned)prop->array_count);
                    return 0;
                }
                memcpy(data, item->val.string.ptr, incoming);
                set_array_count_in(fs, fs->data, prop, (uint32_t)incoming);
                core_log(CORE_LOG_DEBUG,
                    "Updated %s (key=%d) = %zu B\n",
                    prop->cbor_name, prop->cbor_key, incoming);
                return 1;
            }
            break;

        case PROP_TYPE_TEXT:
            if (item->uDataType == QCBOR_TYPE_TEXT_STRING) {
                // Whole or not at all: a truncated name would be another name.
                size_t incoming = item->val.string.len;
                if (incoming >= prop->array_count
                    || memchr(item->val.string.ptr, '\0', incoming) != NULL) {
                    core_log(CORE_LOG_WARNING,
                        "TEXT %s (key=%d): %zu B does not fit %u, or holds a NUL\n",
                        prop->cbor_name, prop->cbor_key,
                        incoming, (unsigned)prop->array_count);
                    return 0;
                }
                memcpy(data, item->val.string.ptr, incoming);
                memset((char *)data + incoming, 0, prop->array_count - incoming);
                core_log(CORE_LOG_DEBUG, "Updated %s (key=%d) = \"%s\"\n",
                         prop->cbor_name, prop->cbor_key, (const char *)data);
                return 1;
            }
            break;

        default:
            break;
    }

    core_log(CORE_LOG_WARNING, "Type mismatch for %s (key=%d): got CBOR type %d\n",
                  prop->cbor_name, prop->cbor_key, item->uDataType);
    return 0;
}

// Apply one feature set's desired properties: a guarded group's into its held
// candidate, the rest live. Returns how many were applied live, or -1 on a
// decode error.
static int decode_feature_set_desired(QCBORDecodeContext *ctx, const feature_set_t *fs, size_t slot)
{
    QCBORItem item;
    QCBORError err;
    int applied = 0;

    core_log(CORE_LOG_DEBUG, "Decoding %s desired properties\n", fs->name);
    guards_begin(slot);

    // Iterate over all items in the feature set map
    // VGetNextConsume gets the next item and fully consumes any nested structures
    while (1) {
        QCBORDecode_VGetNextConsume(ctx, &item);
        err = QCBORDecode_GetError(ctx);
        
        if (err == QCBOR_ERR_NO_MORE_ITEMS) {
            // End of map - this is expected, clear the error
            QCBORDecode_GetAndResetError(ctx);
            break;
        }
        if (err != QCBOR_SUCCESS) {
            core_log(CORE_LOG_ERROR, "CBOR decode error in %s: %d\n", fs->name, err);
            return -1;
        }
        
        // Get the integer key
        int64_t key;
        if (item.uLabelType == QCBOR_TYPE_INT64) {
            key = item.label.int64;
        } else if (item.uLabelType == QCBOR_TYPE_UINT64) {
            key = (int64_t)item.label.uint64;
        } else {
            core_log(CORE_LOG_WARNING, "Ignoring non-integer key in %s\n", fs->name);
            continue;
        }
        
        // Look up property by key
        const prop_descriptor_t *prop = find_prop_by_key(fs, key);
        if (prop == NULL) {
            core_log(CORE_LOG_WARNING, "Unknown property key %lld in %s\n", (long long)key, fs->name);
            continue;
        }
        
        // Check if property is writable
        if (!(prop->access & PROP_ACCESS_WRITE)) {
            core_log(CORE_LOG_WARNING, "Property %s (key=%lld) is read-only\n", prop->cbor_name, (long long)key);
            continue;
        }
        
        // Decode the value
        int guard;
        void *held = guard_held(slot, (size_t)(prop - fs->props), &guard);
        if (held != NULL) {
            if (decode_property_from_item(fs, prop, &item, held) > 0) {
                guard_touch(guard);
            }
            continue;
        }
        applied += decode_property_from_item(fs, prop, &item, get_prop_ptr(fs, prop));
    }

    guards_end(slot);
    return applied;
}

// -----------------------------------------------------------------------------
//                          The lock, the table, values
// -----------------------------------------------------------------------------

// How long the outermost hold has lasted, for data_model_stats(). Read and
// written only by the lock's holder, so the lock guards them too.
static uint32_t s_hold_depth;
static uint64_t s_hold_start_ms;
static uint32_t s_long_holds;
static uint32_t s_longest_hold_ms;

bool data_model_lock(uint32_t timeout_ms)
{
    if (!core_dm_lock(timeout_ms)) {
        return false;
    }
    if (s_hold_depth++ == 0) {
        s_hold_start_ms = core_uptime_ms();
    }
    return true;
}

void data_model_unlock(void)
{
    uint32_t long_hold_ms = 0;
    if (s_hold_depth > 0 && --s_hold_depth == 0) {
        uint32_t held_ms = (uint32_t)(core_uptime_ms() - s_hold_start_ms);
        if (held_ms > s_longest_hold_ms) {
            s_longest_hold_ms = held_ms;
        }
        if (held_ms > DM_LONG_HOLD_MS) {
            s_long_holds++;
            long_hold_ms = held_ms;
        }
    }
    core_dm_unlock();
    if (long_hold_ms != 0) {   // logged once released: the log can block
        core_log(CORE_LOG_WARNING, "Data model held %lu ms; a poll meanwhile answers busy\n",
                      (unsigned long)long_hold_ms);
    }
}

size_t data_model_set_count(void)
{
    return s_count;
}

const feature_set_t *data_model_set_at(size_t i)
{
    return i < s_count ? &s_sets[i].fs : NULL;
}

static dm_set_t *entry_by_key(int key)
{
    for (size_t i = 0; i < s_count; i++) {
        if (s_sets[i].fs.cbor_key == key) {
            return &s_sets[i];
        }
    }
    return NULL;
}

// The table entry a set pointer came from (sets are table members).
static const dm_set_t *entry_of(const feature_set_t *fs)
{
    return (const dm_set_t *)((const uint8_t *)fs - offsetof(dm_set_t, fs));
}

const feature_set_t *data_model_find(int key)
{
    dm_set_t *e = entry_by_key(key);
    return e ? &e->fs : NULL;
}

bool data_model_app_owns(const feature_set_t *fs)
{
    return entry_of(fs)->app_owned;
}

bool data_model_is_compiled(const feature_set_t *fs)
{
    return entry_of(fs)->compiled;
}

uint32_t data_model_schema_hash(const feature_set_t *fs)
{
    return entry_of(fs)->hash;
}

void data_model_stats(dm_stats_t *out)
{
    out->sets = s_count;
    out->pool_used = s_pool_used;
    out->snapshot_valid = g_snapshot_valid;
    out->long_holds = s_long_holds;
    out->longest_hold_ms = s_longest_hold_ms;
}

const prop_descriptor_t *data_model_find_prop(const feature_set_t *fs, int64_t key)
{
    return find_prop_by_key(fs, key);
}

void *data_model_value(const feature_set_t *fs, const prop_descriptor_t *prop)
{
    return get_prop_ptr(fs, prop);
}

uint32_t data_model_array_len(const feature_set_t *fs, const prop_descriptor_t *prop)
{
    return get_array_count_from(fs, fs->data, prop);
}

void data_model_set_array_len(const feature_set_t *fs, const prop_descriptor_t *prop, uint32_t len)
{
    set_array_count_in(fs, fs->data, prop, len > prop->array_count ? prop->array_count : len);
}

// A compiled set is reported while its bit is in the enabled mask; a set an
// application registered, from the moment it registers: it takes no bit.
static bool set_enabled(size_t i)
{
    const dm_set_t *e = &s_sets[i];
    return e->compiled ? (features_get_enabled_mask() & e->fs.feature_bit) != 0 : true;
}

// node.featSets: the keys of the sets enabled and present, in table order
// (the compiled sets, then the registered ones as they registered).
static void refresh_feat_sets(void)
{
    node_properties_t *node = features_get_node();
    size_t n = 0;
    memset(node->featSets, 0, sizeof node->featSets);
    for (size_t i = 0; i < s_count && n < NODE_MAX_FEATURE_SETS; i++) {
        if (set_enabled(i)) {
            node->featSets[n++] = (uint8_t)s_sets[i].fs.cbor_key;
        }
    }
}

void data_model_refresh_enabled(void)
{
    refresh_feat_sets();
    data_model_invalidate_snapshot();
}

// -----------------------------------------------------------------------------
//                                  Alarms
// -----------------------------------------------------------------------------
// A set with alarms carries alarm (alarm_state_t), alarms_active,
// alarms_rtn and alarms_ack (uint64 bitmasks), as every alarming set in
// shared/ does. They are found by name, so the engine needs no table of them.

typedef struct {
    uint8_t *state;
    uint64_t *active, *rtn, *ack;
} alarm_props_t;

static void *prop_named(const feature_set_t *fs, const char *name, prop_type_t type)
{
    for (size_t i = 0; i < fs->prop_count; i++) {
        if (fs->props[i].type == type && strcmp(fs->props[i].cbor_name, name) == 0) {
            return get_prop_ptr(fs, &fs->props[i]);
        }
    }
    return NULL;
}

static bool find_alarm_props(const feature_set_t *fs, alarm_props_t *a)
{
    a->state = prop_named(fs, "alarm", PROP_TYPE_UINT8);
    a->active = prop_named(fs, "alarms_active", PROP_TYPE_UINT64);
    a->rtn = prop_named(fs, "alarms_rtn", PROP_TYPE_UINT64);
    a->ack = prop_named(fs, "alarms_ack", PROP_TYPE_UINT64);
    return a->state && a->active && a->rtn;
}

static void alarm_settle(const alarm_props_t *a)
{
    *a->state = *a->active ? ALARM_STATE_ALARM
              : *a->rtn    ? ALARM_STATE_RETURNED_TO_NORMAL
                           : ALARM_STATE_NO_ALARM;
}

bool data_model_alarm_set(const feature_set_t *fs, unsigned alarm_id, bool active)
{
    alarm_props_t a;
    if (alarm_id >= 64 || !find_alarm_props(fs, &a)) {
        return false;
    }
    uint64_t bit = 1ULL << alarm_id;
    if (active) {
        *a.active |= bit;
        *a.rtn &= ~bit;
    } else if (*a.active & bit) {
        *a.active &= ~bit;
        *a.rtn |= bit;
    }
    alarm_settle(&a);
    return true;
}

// alarms_ack is a command, not state: the acknowledged alarms leave
// alarms_rtn and it returns to 0. The engine applies it as the gateway's
// write lands, so no application need (5.5).
static void apply_alarm_ack(const feature_set_t *fs)
{
    alarm_props_t a;
    if (!find_alarm_props(fs, &a) || a.ack == NULL || *a.ack == 0) {
        return;
    }
    *a.rtn &= ~*a.ack;
    *a.ack = 0;
    alarm_settle(&a);
}

// -----------------------------------------------------------------------------
//                                Registration
// -----------------------------------------------------------------------------

static size_t align_up(size_t v, size_t a)
{
    return (v + a - 1) & ~(a - 1);
}

static size_t elem_size(uint8_t type)
{
    switch (type) {
        case PROP_TYPE_BOOL:         return sizeof(bool);
        case PROP_TYPE_UINT8:        return sizeof(uint8_t);
        case PROP_TYPE_UINT16:       return sizeof(uint16_t);
        case PROP_TYPE_UINT32:       return sizeof(uint32_t);
        case PROP_TYPE_INT32:        return sizeof(int32_t);
        case PROP_TYPE_UINT64:       return sizeof(uint64_t);
        case PROP_TYPE_INT64:        return sizeof(int64_t);
        case PROP_TYPE_FLOAT:        return sizeof(float);
        case PROP_TYPE_FLOAT_ARRAY:  return sizeof(float);
        case PROP_TYPE_UINT8_ARRAY:  return sizeof(uint8_t);
        case PROP_TYPE_UINT64_ARRAY: return sizeof(uint64_t);
        case PROP_TYPE_BYTE_STRING:  return sizeof(uint8_t);
        case PROP_TYPE_TEXT:         return sizeof(char);
        default:                     return 0;
    }
}

size_t data_model_value_size(const prop_descriptor_t *p)
{
    return elem_size(p->type) * (p->array_count ? p->array_count : 1);
}

// Lay out a set's values in schema order, each at its natural alignment.
// Offset 0 means "no count property" to the engine, so a set with counts
// starts at 8. Returns the data size; fills offsets when @p descs is given.
static size_t layout_values(const dm_schema_cursor_t *start, bool has_counts, prop_descriptor_t *descs)
{
    dm_schema_cursor_t c = *start;
    dm_schema_prop_t p;
    size_t off = has_counts ? 8 : 0;
    size_t i = 0;
    while (dm_schema_next(&c, &p)) {
        size_t es = elem_size(p.type);
        off = align_up(off, es);
        if (descs) {
            descs[i].offset = (uint16_t)off;
        }
        off += es * (p.array_count ? p.array_count : 1);
        i++;
    }
    return align_up(off, 8);
}

static void write_init(void *dst, uint8_t type, const uint8_t init[8], size_t n)
{
    int64_t iv = 0;
    float fv = 0.0f;
    for (int b = 7; b >= 0; b--) {
        iv = (int64_t)(((uint64_t)iv << 8) | init[b]);
    }
    memcpy(&fv, init, sizeof fv);
    for (size_t i = 0; i < n; i++) {
        switch (type) {
            case PROP_TYPE_BOOL:   ((bool *)dst)[i] = iv != 0; break;
            case PROP_TYPE_UINT8:
            case PROP_TYPE_UINT8_ARRAY:
            case PROP_TYPE_BYTE_STRING: ((uint8_t *)dst)[i] = (uint8_t)iv; break;
            case PROP_TYPE_TEXT:   ((char *)dst)[i] = '\0'; break;
            case PROP_TYPE_UINT16: ((uint16_t *)dst)[i] = (uint16_t)iv; break;
            case PROP_TYPE_UINT32: ((uint32_t *)dst)[i] = (uint32_t)iv; break;
            case PROP_TYPE_INT32:  ((int32_t *)dst)[i] = (int32_t)iv; break;
            case PROP_TYPE_UINT64:
            case PROP_TYPE_UINT64_ARRAY: ((uint64_t *)dst)[i] = (uint64_t)iv; break;
            case PROP_TYPE_INT64:  ((int64_t *)dst)[i] = iv; break;
            case PROP_TYPE_FLOAT:
            case PROP_TYPE_FLOAT_ARRAY: ((float *)dst)[i] = fv; break;
            default: break;
        }
    }
}

// Build a set from a checked schema into a new region at the top of the pool.
static bool build_set(const dm_schema_set_t *hdr, const dm_schema_cursor_t *start,
                      dm_set_t *out, const char **why)
{
    dm_schema_cursor_t c = *start;
    dm_schema_prop_t p;
    size_t names = hdr->name_len + 1u;
    bool has_counts = false;
    while (dm_schema_next(&c, &p)) {
        names += p.name_len + 1u;
        has_counts |= p.count_index != DM_SCHEMA_NO_COUNT;
    }
    size_t descs_size = align_up(hdr->prop_count * sizeof(prop_descriptor_t), 8);
    size_t names_size = align_up(names, 8);
    size_t data_size = layout_values(start, has_counts, NULL);
    size_t region_size = descs_size + names_size + 2 * data_size;
    if (data_size > UINT16_MAX) {
        *why = "the set's values are too large";
        return false;
    }
    if (region_size > DM_POOL_SIZE - s_pool_used) {
        *why = "the data model pool is full";
        return false;
    }

    uint8_t *region = &s_pool[s_pool_used];
    prop_descriptor_t *descs = (prop_descriptor_t *)region;
    char *name = (char *)(region + descs_size);
    uint8_t *data = region + descs_size + names_size;
    uint8_t *snapshot = data + data_size;
    memset(region, 0, region_size);

    *out = (dm_set_t){
        .fs = {
            .name = name,
            .cbor_key = hdr->set_key,
            .feature_bit = 0,   // a registered set takes no enable bit
            .props = descs,
            .prop_count = hdr->prop_count,
            .data_size = data_size,
            .data = data,
            .snapshot = snapshot,
        },
        .app_owned = true,
        .hash = hdr->hash,
        .region = region,
        .region_size = region_size,
    };
    memcpy(name, hdr->name, hdr->name_len);
    name += hdr->name_len + 1u;

    (void)layout_values(start, has_counts, descs);
    c = *start;
    size_t i = 0;
    while (dm_schema_next(&c, &p)) {
        prop_descriptor_t *d = &descs[i];
        memcpy(name, p.name, p.name_len);
        d->cbor_name = name;
        name += p.name_len + 1u;
        d->cbor_key = p.key;
        d->type = (prop_type_t)p.type;
        d->access = p.access;
        d->change_detect = p.change_detect;
        d->array_count = p.array_count;
        if (p.access & PROP_ACCESS_VOLATILE) {
            out->fs.volatile_prop_mask |= 1ULL << i;
        }
        write_init(data + d->offset, p.type, p.init, p.array_count ? p.array_count : 1);
        i++;
    }
    c = *start;
    i = 0;
    while (dm_schema_next(&c, &p)) {
        if (p.count_index != DM_SCHEMA_NO_COUNT) {
            descs[i].count_offset = descs[p.count_index].offset;
        }
        i++;
    }
    memcpy(snapshot, data, data_size);
    s_pool_used += region_size;
    return true;
}

// Keep the values of properties whose key, type and length did not change.
static void copy_values(const feature_set_t *from, const feature_set_t *to)
{
    for (size_t i = 0; i < to->prop_count; i++) {
        const prop_descriptor_t *n = &to->props[i];
        const prop_descriptor_t *o = find_prop_by_key(from, n->cbor_key);
        if (o != NULL && o->type == n->type && o->array_count == n->array_count) {
            memcpy(get_prop_ptr(to, n), get_prop_ptr(from, o), data_model_value_size(n));
        }
    }
}

static void guards_repoint(const uint8_t *region, size_t size);

// Return a region to the pool: everything above it moves down, and the sets
// and guards living there are re-pointed. Nothing outside the table and the
// guards keeps a pointer into the pool across a lock hold.
static void free_region(uint8_t *region, size_t size)
{
    guards_repoint(region, size);
    size_t tail = (size_t)(&s_pool[s_pool_used] - (region + size));
    memmove(region, region + size, tail);
    s_pool_used -= size;
    for (size_t i = 0; i < s_count; i++) {
        dm_set_t *e = &s_sets[i];
        if (e->region == NULL || e->region < region) {
            continue;
        }
        e->region -= size;
        prop_descriptor_t *descs = (prop_descriptor_t *)((uint8_t *)e->fs.props - size);
        for (size_t j = 0; j < e->fs.prop_count; j++) {
            descs[j].cbor_name -= size;
        }
        e->fs.props = descs;
        e->fs.name -= size;
        e->fs.data = (uint8_t *)e->fs.data - size;
        e->fs.snapshot = (uint8_t *)e->fs.snapshot - size;
    }
}

// A blob for a compiled set matches it property for property.
static bool matches_compiled(const feature_set_t *fs, const dm_schema_cursor_t *start)
{
    dm_schema_cursor_t c = *start;
    dm_schema_prop_t p;
    size_t i = 0;
    while (dm_schema_next(&c, &p)) {
        if (i >= fs->prop_count) {
            return false;
        }
        const prop_descriptor_t *d = &fs->props[i++];
        if (d->cbor_key != p.key || d->type != p.type || d->access != p.access
            || d->array_count != p.array_count) {
            return false;
        }
    }
    return i == fs->prop_count;
}

// The blob's NV properties fit the image's NV layout. Its key and name are
// its own: keys are unique within the core and one pack, which the build
// checks (shared/feature_allocation.lock.yaml), so the node checks only that
// the key is not a compiled set's (data_model_register()) and that no other
// present set has the name, which the console and the logs go by.
static bool check_identity(const dm_schema_set_t *hdr, const dm_schema_cursor_t *start,
                           const char **why)
{
    for (size_t i = 0; i < s_count; i++) {
        const feature_set_t *fs = &s_sets[i].fs;
        if (fs->cbor_key != hdr->set_key && strlen(fs->name) == hdr->name_len
            && memcmp(fs->name, hdr->name, hdr->name_len) == 0) {
            *why = "a present set of another key has this name";
            return false;
        }
    }
    dm_schema_cursor_t c = *start;
    dm_schema_prop_t p;
    while (dm_schema_next(&c, &p)) {
        if ((p.access & PROP_ACCESS_NV)
            && (hdr->set_key > FEATURES_NV_MAX_FEATURE_KEY || p.key > FEATURES_NV_MAX_PROP_KEY)) {
            *why = "an NV property is outside the image's NV layout";
            return false;
        }
    }
    return true;
}

int data_model_register(const uint8_t *blob, size_t len, bool take_over,
                        const feature_set_t **out, dm_reg_result_t *result,
                        const char **why)
{
    dm_schema_set_t hdr;
    dm_schema_cursor_t start;
    if (!dm_schema_open(blob, len, &hdr, &start, why) || !check_identity(&hdr, &start, why)) {
        return -1;
    }

    dm_set_t *existing = entry_by_key(hdr.set_key);
    if (existing != NULL && existing->compiled) {
        if (!take_over || hdr.set_key != FEATURE_KEY_PWR) {
            *why = "the core owns this set (only pwr may be taken over)";
            return -1;
        }
        if (!matches_compiled(&existing->fs, &start)) {
            *why = "the application's pwr differs from the core's: build both from one data model";
            return -1;
        }
        *result = existing->app_owned ? DM_REG_SAME : DM_REG_TAKEN;
        existing->app_owned = true;
        guards_drop_disarmed((size_t)(existing - s_sets));
        *out = &existing->fs;
        return 0;
    }
    if (take_over) {
        *why = "take_over is for a core set";
        return -1;
    }
    if (existing != NULL && existing->hash == hdr.hash) {
        *result = DM_REG_SAME;
        // The application registering it again after a soft restart: a guard
        // it does not arm again now (in the same dm.batch()) is its no more.
        guards_drop_disarmed((size_t)(existing - s_sets));
        *out = &existing->fs;
        return 0;
    }
    if (existing == NULL && s_count >= DM_MAX_SETS) {
        *why = "too many sets registered";
        return -1;
    }
    dm_set_t built;
    if (!build_set(&hdr, &start, &built, why)) {
        return -1;
    }
    size_t index;
    if (existing == NULL) {
        index = s_count++;
        *result = DM_REG_NEW;
    } else {
        index = (size_t)(existing - s_sets);
        copy_values(&existing->fs, &built.fs);
        memcpy(built.fs.snapshot, built.fs.data, built.fs.data_size);
        uint8_t *old_region = existing->region;
        size_t old_size = existing->region_size;
        s_sets[index] = built;
        free_region(old_region, old_size);
        // A new schema: its groups may no longer mean anything. Dropped only
        // once the update has succeeded, so a failed one keeps them; the
        // application guards it again, in the same dm.batch() (5.5).
        guards_drop_slot(index);
        *result = DM_REG_UPDATED;
    }
    if (*result == DM_REG_NEW) {
        s_sets[index] = built;
    }
    g_unacked[index] = 0;
    data_model_invalidate_snapshot();
    refresh_feat_sets();
    *out = &s_sets[index].fs;
    return 0;
}

size_t data_model_index(const feature_set_t *fs)
{
    for (size_t i = 0; i < s_count; i++) {
        if (&s_sets[i].fs == fs) {
            return i;
        }
    }
    return SIZE_MAX;
}

void data_model_clear_registered(void)
{
    for (size_t i = 0; i < s_count; i++) {
        guards_drop_slot(i);
    }
    for (size_t i = 0; i < s_compiled_count; i++) {
        s_sets[i].app_owned = false;
    }
    for (size_t i = s_compiled_count; i < s_count; i++) {
        g_unacked[i] = 0;
    }
    g_written_mask &= (s_compiled_count >= 32) ? UINT32_MAX : ((1UL << s_compiled_count) - 1UL);
    s_count = s_compiled_count;
    s_pool_used = 0;
    data_model_invalidate_snapshot();
    refresh_feat_sets();
}

// -----------------------------------------------------------------------------
//                  Guarded groups (data_model.h, nodescale.dm.validate)
// -----------------------------------------------------------------------------

// Each member is held in an 8-byte cell, in the order of the set's
// properties: [pending][scratch][refused], n cells each, from the pool.
#define CELL 8u

typedef struct {
    bool used;
    bool armed;          // the application has a callback for it
    bool touched;        // this poll wrote a member (process_args)
    bool pending;        // a candidate waits for the application
    bool have_refused;   // refused holds a candidate refused with refused_code
    uint8_t n;           // members
    uint8_t refused_code;
    uint8_t reported_code;   // the refusal last reported, so a repeat is not
    size_t slot;
    uint64_t props;
    uint8_t *held;
    uint32_t generation;
    uint64_t since_ms;
} dm_guard_t;

static dm_guard_t s_guards[DM_MAX_GUARDS];
static uint32_t s_guard_ask;       // guards to ask about (data_model_take_guard_mask)
static uint32_t s_generation;
static uint16_t s_refused_seq;

static uint8_t *held_pending(const dm_guard_t *g) { return g->held; }
static uint8_t *held_scratch(const dm_guard_t *g) { return g->held + g->n * CELL; }
static uint8_t *held_refused(const dm_guard_t *g) { return g->held + 2u * g->n * CELL; }

static const feature_set_t *guard_fs(const dm_guard_t *g)
{
    return &s_sets[g->slot].fs;
}

// Copy the group's live values into @p cells (to_live false), or @p cells
// into the live values (to_live true).
static void group_copy(const dm_guard_t *g, uint8_t *cells, bool to_live)
{
    const feature_set_t *fs = guard_fs(g);
    if (!to_live) {
        memset(cells, 0, g->n * CELL);
    }
    size_t m = 0;
    for (size_t i = 0; i < fs->prop_count; i++) {
        if (!((g->props >> i) & 1u)) {
            continue;
        }
        void *live = get_prop_ptr(fs, &fs->props[i]);
        size_t size = data_model_value_size(&fs->props[i]);
        if (to_live) {
            memcpy(live, cells + m * CELL, size);
        } else {
            memcpy(cells + m * CELL, live, size);
        }
        m++;
    }
}

static bool cells_equal(const dm_guard_t *g, const uint8_t *a, const uint8_t *b)
{
    return memcmp(a, b, g->n * CELL) == 0;
}

// app.wrRefused, found by name: an image without the app set reports nothing.
static uint32_t *wr_refused_value(void)
{
    for (size_t i = 0; i < s_compiled_count; i++) {
        const feature_set_t *fs = &s_sets[i].fs;
        if (strcmp(fs->name, "app") != 0) {
            continue;
        }
        for (size_t j = 0; j < fs->prop_count; j++) {
            if (fs->props[j].type == PROP_TYPE_UINT32 && strcmp(fs->props[j].cbor_name, "wrRefused") == 0) {
                return (uint32_t *)get_prop_ptr(fs, &fs->props[j]);
            }
        }
    }
    return NULL;
}

// The live values stay. A refusal is reported (app.wrRefused, the log) unless
// it repeats the last one reported for the guard.
static void refuse(dm_guard_t *g, uint8_t code, const uint8_t *candidate)
{
    g->pending = false;
    s_guard_ask &= ~(1UL << (g - s_guards));
    bool remembered = code != DM_REFUSED_BUSY && code != DM_REFUSED_NO_APP;
    if (remembered) {
        memcpy(held_refused(g), candidate, g->n * CELL);
        g->have_refused = true;
        g->refused_code = code;
    }
    if (code == DM_REFUSED_NO_APP && g->reported_code == code) {
        return;   // the gateway's resend while no application runs
    }
    g->reported_code = code;
    s_refused_seq++;
    uint32_t *w = wr_refused_value();
    if (w != NULL) {
        *w = ((uint32_t)(uint8_t)guard_fs(g)->cbor_key << 24) | ((uint32_t)code << 16) | s_refused_seq;
    }
    core_log(CORE_LOG_WARNING, "dm: %s write refused by the application (code %u)\n",
             guard_fs(g)->name, (unsigned)code);
}

static void guards_begin(size_t slot)
{
    for (size_t k = 0; k < DM_MAX_GUARDS; k++) {
        dm_guard_t *g = &s_guards[k];
        if (g->used && g->slot == slot) {
            g->touched = false;
            group_copy(g, held_scratch(g), false);
        }
    }
}

static void *guard_held(size_t slot, size_t prop, int *guard)
{
    for (size_t k = 0; k < DM_MAX_GUARDS; k++) {
        dm_guard_t *g = &s_guards[k];
        if (!g->used || g->slot != slot || !((g->props >> prop) & 1u)) {
            continue;
        }
        *guard = (int)k;
        return held_scratch(g) + __builtin_popcountll(g->props & ((1ULL << prop) - 1u)) * CELL;
    }
    return NULL;
}

static void guard_touch(int guard)
{
    s_guards[guard].touched = true;
}

// What this poll's candidate for each touched guard of @p slot comes to.
static void guards_end(size_t slot)
{
    for (size_t k = 0; k < DM_MAX_GUARDS; k++) {
        dm_guard_t *g = &s_guards[k];
        if (!g->used || g->slot != slot || !g->touched) {
            continue;
        }
        g->touched = false;
        uint8_t *cand = held_scratch(g);
        uint8_t live[DM_GUARD_MAX_PROPS * CELL];
        group_copy(g, live, false);
        if (cells_equal(g, cand, live)) {
            // Nothing would change (the echo after an accept, or a desired
            // value set back): written, as an unguarded write is.
            g->pending = false;
            s_guard_ask &= ~(1UL << k);
            g_written_mask |= 1UL << slot;
        } else if (g->pending && cells_equal(g, cand, held_pending(g))) {
            // The gateway's resend while the answer is awaited.
        } else if (!g->armed) {
            refuse(g, DM_REFUSED_NO_APP, cand);
        } else if (g->have_refused && cells_equal(g, cand, held_refused(g))) {
            g->pending = false;   // refused before: refused again, unasked
            s_guard_ask &= ~(1UL << k);
        } else {
            memcpy(held_pending(g), cand, g->n * CELL);
            g->pending = true;
            s_generation = (s_generation + 1u) & DM_GUARD_GEN_MASK;
            s_generation += s_generation == 0;
            g->generation = s_generation;
            g->since_ms = core_uptime_ms();
            s_guard_ask |= 1UL << k;
        }
    }
}

static void guard_free(dm_guard_t *g)
{
    uint8_t *held = g->held;
    size_t size = 3u * g->n * CELL;
    s_guard_ask &= ~(1UL << (g - s_guards));
    *g = (dm_guard_t){ 0 };
    free_region(held, size);
}

static void guards_drop(size_t slot, bool disarmed_only)
{
    for (size_t k = 0; k < DM_MAX_GUARDS; k++) {
        const dm_guard_t *g = &s_guards[k];
        if (g->used && g->slot == slot && !(disarmed_only && g->armed)) {
            guard_free(&s_guards[k]);
        }
    }
}

static void guards_drop_slot(size_t slot)
{
    guards_drop(slot, false);
}

static void guards_drop_disarmed(size_t slot)
{
    guards_drop(slot, true);
}

static void guards_repoint(const uint8_t *region, size_t size)
{
    for (size_t k = 0; k < DM_MAX_GUARDS; k++) {
        dm_guard_t *g = &s_guards[k];
        if (g->used && g->held > region) {
            g->held -= size;
        }
    }
}

int data_model_guard_add(const feature_set_t *fs, uint64_t props, const char **why)
{
    size_t slot = data_model_index(fs);
    if (slot == SIZE_MAX || !data_model_app_owns(fs)) {
        *why = "the core owns it";
        return -1;
    }
    if (props == 0 || (fs->prop_count < 64 && (props >> fs->prop_count) != 0)) {
        *why = "no such property";
        return -1;
    }
    unsigned n = (unsigned)__builtin_popcountll(props);
    if (n > DM_GUARD_MAX_PROPS) {
        *why = "over 16 properties";
        return -1;
    }
    for (size_t i = 0; i < fs->prop_count; i++) {
        const prop_descriptor_t *p = &fs->props[i];
        if (((props >> i) & 1u)
            && (!(p->access & PROP_ACCESS_WRITE) || !(p->access & PROP_ACCESS_NV) || p->array_count != 0)) {
            *why = "not an RW_NV scalar";
            return -1;
        }
    }
    int free_k = -1;
    for (size_t k = 0; k < DM_MAX_GUARDS; k++) {
        dm_guard_t *g = &s_guards[k];
        if (!g->used) {
            free_k = free_k < 0 ? (int)k : free_k;
        } else if (g->slot == slot && g->props == props) {
            g->armed = true;
            g->reported_code = 0;
            g->have_refused = false;   // a new application may accept what the last refused
            return (int)k;
        } else if (g->slot == slot && (g->props & props) != 0) {
            *why = "in another group";
            return -1;
        }
    }
    if (free_k < 0) {
        *why = "4 groups already";
        return -1;
    }
    size_t size = 3u * n * CELL;
    if (size > DM_POOL_SIZE - s_pool_used) {
        *why = "the data model pool is full";
        return -1;
    }
    dm_guard_t *g = &s_guards[free_k];
    *g = (dm_guard_t){
        .used = true, .armed = true, .n = (uint8_t)n, .slot = slot, .props = props,
        .held = &s_pool[s_pool_used],
    };
    memset(g->held, 0, size);
    s_pool_used += size;
    return free_k;
}

void data_model_guard_remove(int guard)
{
    if (guard >= 0 && guard < DM_MAX_GUARDS && s_guards[guard].used) {
        guard_free(&s_guards[guard]);
    }
}

void data_model_guards_disarm(void)
{
    for (size_t k = 0; k < DM_MAX_GUARDS; k++) {
        dm_guard_t *g = &s_guards[k];
        if (!g->used) {
            continue;
        }
        g->armed = false;
        if (g->pending) {
            refuse(g, DM_REFUSED_NO_APP, held_pending(g));
        }
    }
}

uint32_t data_model_take_guard_mask(void)
{
    uint32_t m = s_guard_ask;
    s_guard_ask = 0;
    return m;
}

bool data_model_guard_pending(int guard, const feature_set_t **fs, uint64_t *props,
                              uint32_t *generation)
{
    if (guard < 0 || guard >= DM_MAX_GUARDS || !s_guards[guard].used || !s_guards[guard].pending) {
        return false;
    }
    const dm_guard_t *g = &s_guards[guard];
    *fs = guard_fs(g);
    *props = g->props;
    *generation = g->generation;
    return true;
}

const void *data_model_guard_value(int guard, size_t prop)
{
    const feature_set_t *fs;
    uint64_t props;
    uint32_t gen;
    if (prop >= 64 || !data_model_guard_pending(guard, &fs, &props, &gen) || !((props >> prop) & 1u)) {
        return NULL;
    }
    return held_pending(&s_guards[guard]) + __builtin_popcountll(props & ((1ULL << prop) - 1u)) * CELL;
}

bool data_model_guard_verdict(int guard, uint32_t generation, uint8_t code)
{
    const feature_set_t *fs;
    uint64_t props;
    uint32_t gen;
    if (!data_model_guard_pending(guard, &fs, &props, &gen) || gen != generation) {
        return false;
    }
    dm_guard_t *g = &s_guards[guard];
    if (code != 0) {
        refuse(g, code, held_pending(g));
        return true;
    }
    group_copy(g, held_pending(g), true);
    g->pending = false;
    g->reported_code = 0;
    g->have_refused = false;   // the group moved on: the old refusal is no longer the answer
    g_written_mask |= 1UL << g->slot;
    return true;
}

void data_model_guard_tick(uint64_t now_ms)
{
    for (size_t k = 0; k < DM_MAX_GUARDS; k++) {
        dm_guard_t *g = &s_guards[k];
        if (g->used && g->pending && now_ms - g->since_ms >= DM_GUARD_ANSWER_MS) {
            refuse(g, DM_REFUSED_BUSY, held_pending(g));
        }
    }
}
