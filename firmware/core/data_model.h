// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* Data Model Engine
 *
 * The generic engine for CBOR encoding and decoding, change detection and
 * differential updates. It is descriptor-driven: encode, decode and change
 * detection read each property's offset, type and array count, never a
 * set-specific struct.
 *
 * Its sets are the image's compiled-in ones (features.h, generated with
 * --runtime-sets) and those an application registers while the image runs
 * (TheoryOfOps.md 5.3): a registered set's descriptors, live values and
 * snapshot are built from its schema blob (dm_schema.h) in a fixed pool. The
 * image need not know a set to register it: the blob is its identity, and
 * its key is unique within the core and the application's pack, not across
 * every application (TheoryOfOps.md 5.3). Registration is idempotent, and sets
 * outlive the application that registered them, until a reboot or an
 * application of another pack (data_model_clear_registered()).
 *
 * What the gateway sees is a compiled set enabled in node.featureMask, and
 * every registered set: a registered set takes no enable bit, and is
 * reported from the moment it registers. node.featSets names exactly the
 * sets reported. A desired value the gateway sends for a set not present is
 * skipped without error: the gateway re-sends it until the set registers.
 *
 * Locking: the data model has one lock (data_model_lock()). Every function
 * below runs with it held, except data_model_init() and the lock functions;
 * holding it across a request's decode and its reply keeps a reply from
 * seeing a half-written set. Nothing that holds it calls into Python.
 */

#ifndef DATA_MODEL_H
#define DATA_MODEL_H

#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include "features.h"
#include "qcbor/qcbor_decode.h"
#include "qcbor/qcbor_encode.h"
#include "rpc_reply.h"

// Application sets registered at once, and the pool their descriptors,
// names, values and snapshots come from (TheoryOfOps.md 5.11).
#define DM_MAX_APP_SETS  8
#define DM_MAX_SETS      (FEATURE_SET_COUNT + DM_MAX_APP_SETS)
#ifndef DM_POOL_SIZE
#define DM_POOL_SIZE     (8 * 1024)
#endif

typedef enum {
  DM_REG_NEW,       // built from the schema; values at their init values
  DM_REG_SAME,      // already registered with this schema; values kept
  DM_REG_UPDATED,   // the schema changed: rebuilt, values of unchanged properties kept
  DM_REG_TAKEN,     // a core set the application took over (pwr)
} dm_reg_result_t;

typedef struct {
  size_t sets;          // sets present, compiled and registered
  size_t pool_used;     // bytes of the pool in use
  bool snapshot_valid;  // false: the next get is a full report
  uint32_t long_holds;       // holds of the lock longer than DM_LONG_HOLD_MS
  uint32_t longest_hold_ms;  // the longest hold since boot
} dm_stats_t;

/** A hold of the lock longer than this is counted and logged: a gateway poll
 *  that arrives during one answers busy (5.03). */
#define DM_LONG_HOLD_MS 50

// -----------------------------------------------------------------------------
//                          Lifecycle and the lock
// -----------------------------------------------------------------------------

/** Initialise the compiled-in sets. Call once, after the feature mask is set. */
void data_model_init(void);

/** Take the lock, waiting up to @p timeout_ms (UINT32_MAX: for ever; 0: only
 *  if it is free). Recursive: the holder may take it again. */
bool data_model_lock(uint32_t timeout_ms);
void data_model_unlock(void);

// -----------------------------------------------------------------------------
//                          Sets and registration
// -----------------------------------------------------------------------------

/** How many sets are present: compiled ones by id, then registered ones in
 *  the order they first registered. Indices are stable until reboot. */
size_t data_model_set_count(void);

/** The present set at index @p i (below data_model_set_count()). */
const feature_set_t *data_model_set_at(size_t i);

/** The present set with CBOR key @p key, or NULL. */
const feature_set_t *data_model_find(int key);

/** True for a set an application registered or took over: one it may write. */
bool data_model_app_owns(const feature_set_t *fs);

/** True for a set compiled into the image. */
bool data_model_is_compiled(const feature_set_t *fs);

/** The index (data_model_set_at()) of a present set, or SIZE_MAX. */
size_t data_model_index(const feature_set_t *fs);

/**
 * Drop every registered set, and hand pwr back to the core: an application of
 * another pack is starting, whose keys may mean other sets. The pool empties,
 * the next get is a full report, and node.featSets is refreshed. Indices of
 * registered sets are reused.
 */
void data_model_clear_registered(void);

/** The enabled mask changed: refresh node.featSets, and make the next get a
 *  full report. */
void data_model_refresh_enabled(void);

/** The schema hash a registered set was built from (0 for a compiled set). */
uint32_t data_model_schema_hash(const feature_set_t *fs);

/**
 * Register a set from its schema blob (TheoryOfOps.md 5.3).
 *
 * The blob is checked (dm_schema_open()), its NV properties must fit the
 * image's NV layout, and no present set of another key may have its name.
 * Its key and name are otherwise its own: the image need not know the set.
 * A compiled set is the core's and refuses registration, except that
 * @p take_over hands pwr to the application when the blob matches the
 * compiled set property for property. A set already registered under the
 * key with another schema is rebuilt (an application update).
 *
 * A new or updated set invalidates the snapshot, so the next get is a full
 * report, and refreshes node.featSets. The caller restores the set's NV
 * properties (nv_mgr) after a NEW or UPDATED registration.
 *
 * @param out  Out: the set, on success.
 * @param why  Out: on failure, a static string saying why.
 * @return 0 and the result in @p result, or -1.
 */
int data_model_register(const uint8_t *blob, size_t len, bool take_over,
                        const feature_set_t **out, dm_reg_result_t *result,
                        const char **why);

void data_model_stats(dm_stats_t *out);

// -----------------------------------------------------------------------------
//                          Values
// -----------------------------------------------------------------------------

/** The property of @p fs with CBOR key @p key, or NULL. */
const prop_descriptor_t *data_model_find_prop(const feature_set_t *fs, int64_t key);

/** Bytes a property's value takes: an array's whole capacity. */
size_t data_model_value_size(const prop_descriptor_t *prop);

/** Where a property's live value is. */
void *data_model_value(const feature_set_t *fs, const prop_descriptor_t *prop);

/** An array property's active length, or its fixed length when it has no
 *  count property. */
uint32_t data_model_array_len(const feature_set_t *fs, const prop_descriptor_t *prop);

/** Set an array property's active length (no-op without a count property). */
void data_model_set_array_len(const feature_set_t *fs, const prop_descriptor_t *prop, uint32_t len);

/**
 * Raise or clear alarm @p alarm_id (0-63) of a set with the alarm properties
 * (alarm, alarms_active, alarms_rtn): a cleared alarm becomes returned to
 * normal until the gateway acknowledges it through alarms_ack, and alarm
 * follows (active, else returned to normal, else none).
 * @return false when the set has no alarm properties or the id is out of range.
 */
bool data_model_alarm_set(const feature_set_t *fs, unsigned alarm_id, bool active);

// -----------------------------------------------------------------------------
//                          The gateway protocol
// -----------------------------------------------------------------------------

/**
 * @brief Update the snapshot to current state (call after sending differential response)
 */
void data_model_update_snapshot(void);

/**
 * @brief Invalidate the current snapshot (forces full fget on next get)
 */
void data_model_invalidate_snapshot(void);

/**
 * @brief Check if there are any changes since last snapshot
 * @return true if changes exist, false if no changes
 */
bool data_model_has_changes(void);

/**
 * @brief Process the args array of a get/fget RPC.
 *
 * Args wire format: [<desired_properties>, <ondemand_targets>, <ack seq>]
 *
 *   desired_properties: {fkey: {pkey: value, ...}, ...}  (map of maps)
 *   ondemand_targets:   {fkey: [pkey, ...], ...}         (map of int arrays, optional)
 *
 * The desired_properties map is applied to the live data immediately, and a
 * nonzero alarms_ack among them is applied at once: the acknowledged bits
 * leave alarms_rtn. The ondemand_targets map is reduced into @p targeted[]
 * as a bitmask per present set (indexed like data_model_set_at()): bit i is set
 * if property i of that set was named. The caller passes @p targeted on to
 * data_model_build_get_reply() to force-report those props regardless of
 * deadband on this poll cycle.
 *
 * Old gateways send a 0- or 1-element args array; we treat the missing 2nd
 * element as no targets. Unknown fkeys / pkeys, and sets enabled but not
 * registered, are silently skipped.
 *
 * @param args_decoder QCBOR decoder context positioned at the args array
 * @param targeted     Out-param, must point to DM_MAX_SETS slots; zeroed on entry.
 *                     Pass through to data_model_build_get_reply(). fget
 *                     callers pass NULL.
 * @return 0 on success, -1 on error
 */
int data_model_process_args(QCBORDecodeContext *args_decoder,
                            uint64_t targeted[DM_MAX_SETS]);

/**
 * @brief The slots (bit i: data_model_set_at(i)) of every feature set
 *        data_model_process_args() has written a property of since the last
 *        call, then clear them.
 *
 * A property counts as written when the gateway sent a value for it that the
 * data model accepted (writable, right type, in range), whether or not the
 * value changed.
 */
uint32_t data_model_take_written_mask(void);

/**
 * @brief Build the reply to fget (full get - all implemented properties)
 *
 * The CBOR data model is encoded into @p buf and the reply views it. A
 * successful encode commits the report: the diff snapshot advances and every
 * reported property is held as unacknowledged until the gateway echoes the
 * report sequence, so a reply lost on the way is re-sent by the next get.
 *
 * @param buf Buffer the body is encoded into (one datagram's payload)
 * @return 2.05 with the data model, or 5.00 "CBOR encoding error"
 */
rpc_reply_t data_model_build_fget_reply(UsefulBuf buf);

/**
 * @brief Build the reply to get (differential - only changed properties)
 * @param buf        Buffer the body is encoded into (one datagram's payload)
 * @param targeted   Per-set bitmask of force-report props (from
 *                   data_model_process_args). Pass NULL or all-zero array
 *                   for plain differential get.
 * @return 2.05 with the changed properties, or 5.00 "CBOR encoding error"
 */
rpc_reply_t data_model_build_get_reply(UsefulBuf buf,
                                       const uint64_t targeted[DM_MAX_SETS]);

// -----------------------------------------------------------------------------
//                  Guarded groups: a write the application approves
// -----------------------------------------------------------------------------
//
// A guard is a group of RW_NV scalar properties of one application set that
// the gateway's writes reach only through the application (nodescale.dm.validate,
// TheoryOfOps.md 5.5). data_model_process_args() decodes a write touching a
// group into the group's held candidate (the live values with this poll's
// writes over them), never into the live values, and the reply reports the
// live ones. A candidate equal to the live values applies at once, as an
// unguarded write does (written, nothing asked); one equal to the candidate
// already waiting changes nothing; one equal to the last refused is refused
// again without asking; any other becomes the guard's pending candidate under
// a new generation, and data_model_take_guard_mask() names it for the
// application to be asked. data_model_guard_verdict() then applies or drops
// it. Guards outlive the application, as sets do: the application's soft
// restart disarms them (data_model_guards_disarm()), and a write to a guard
// not armed is refused at once with DM_REFUSED_NO_APP. A set rebuilt by a new
// schema, and data_model_clear_registered(), drop its guards.

#define DM_MAX_GUARDS        4
#define DM_GUARD_MAX_PROPS   16      // members of one group
#define DM_GUARD_ANSWER_MS   2000    // then DM_REFUSED_BUSY
#define DM_GUARD_GEN_MASK    0xFFFFFFu   // generations are 1 to this: a verdict packs in 32 bits with its code

// A verdict: 0 accepts; 1 to DM_REFUSED_APP_MAX is the application's own
// refusal; the rest are the core's.
#define DM_REFUSED_APP_MAX   239
#define DM_REFUSED_ERROR     253     // the callback raised, or answered nonsense: remembered
#define DM_REFUSED_BUSY      254     // no answer within DM_GUARD_ANSWER_MS: not remembered
#define DM_REFUSED_NO_APP    255     // no application armed the guard: not remembered

/**
 * Guard a group of @p fs's properties (bit i: fs->props[i]). Each must be an
 * RW_NV scalar, in no other guard. A group equal to an existing guard's
 * returns that guard (re-armed). Its held values take 2 x 8 bytes a member
 * from the pool. The guard starts armed.
 * @return the guard (0 to DM_MAX_GUARDS - 1), or -1 with @p why.
 */
int data_model_guard_add(const feature_set_t *fs, uint64_t props, const char **why);

/** Drop a guard: its pending candidate with it; writes apply at once again. */
void data_model_guard_remove(int guard);

/** The application's soft restart: every guard stays, disarmed, and a pending
 *  candidate is refused DM_REFUSED_NO_APP. */
void data_model_guards_disarm(void);

/** The guards (bit g) with a pending candidate the application has not yet
 *  been asked about, then clear them. */
uint32_t data_model_take_guard_mask(void);

/**
 * A guard's set, group and pending generation. Values: data_model_guard_value().
 * @return false when the guard does not exist or has nothing pending.
 */
bool data_model_guard_pending(int guard, const feature_set_t **fs, uint64_t *props,
                              uint32_t *generation);

/** Where member @p prop (an index of the set's props) of a guard's pending
 *  candidate is held: the same type and size as the live value. NULL when
 *  @p prop is not a member or nothing is pending. */
const void *data_model_guard_value(int guard, size_t prop);

/**
 * The application's answer for @p generation of @p guard (0 accepts). A stale
 * generation is dropped. Accepted, the candidate becomes live and its set's
 * slot is added to the written mask (data_model_take_written_mask()); the
 * caller commits NV and notifies, as for a poll's writes. Refused, the live
 * values stay, and a remembered code is kept against the candidate.
 * @return true when the verdict was applied.
 */
bool data_model_guard_verdict(int guard, uint32_t generation, uint8_t code);

/** Refuse DM_REFUSED_BUSY every pending candidate older than
 *  DM_GUARD_ANSWER_MS at @p now_ms (core_uptime_ms()). */
void data_model_guard_tick(uint64_t now_ms);

#endif /* DATA_MODEL_H */
