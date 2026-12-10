// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* nv_stage: nodescale.nv's records for an application on trial of another pack.
 *
 * The records (nodescale.nv's keys 0 to 255) belong to one pack, as the
 * application sets' do (bundle_mgr.c, NV_KEY_APP_PACK). An application of
 * another pack on trial reads and writes the same keys in a range of their
 * own (NV_KEY_APP_STAGE_MIN), empty when its trial starts: a fresh store from
 * its first second, with no error to handle. When the trial passes, the
 * records the old pack kept are deleted and the staged ones moved in
 * (nv_stage_adopt()); when it fails, the staged ones go and the old pack's
 * are as they were (nv_stage_clear()). A power loss that starts the trial
 * again keeps them.
 *
 * NV_KEY_APP_STAGE says whose records the staging range holds, from the
 * trial's start, and that they passed, from just before the rename (unmarked
 * if the trial fails after all): so a pass whose move could not commit keeps
 * them its pack's (its application and its safe hold read them, and no
 * install drops them or writes into them before they move in).
 *
 * The move is restartable: NV_KEY_APP_MOVE names the new pack and commits it
 * (NVM3 writes each record whole or not at all), and a boot that finds it
 * finishes it (nv_stage_resume()) before anything reads a record.
 *
 * The move's room is kept from the trial: a staged write that would leave
 * NVM3 less than the pass's own writes need (NV_STAGE_RESERVE) fails as a
 * full store does (nv_stage_put()), so a trial cannot fill the store past
 * the point where its pass can commit (core/tests/test_nv_reserve.c, against
 * the SDK's NVM3). The room is reckoned as NVM3's once it repacks: the live
 * records against its pages, so an update's old copy and a deleted record
 * count as room (a rewrite, or a write-back after a delete, is never refused
 * for them), and a refusal costs no repack.
 *
 * NVM3 only, so the host tests drive it (core/tests/test_nv_stage.c).
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "nvm3_default.h"

#define NV_STAGE_CHUNK 32   // keys enumerated at a time: NVM3 gives them in no order
#define NV_STAGE_PACK_MAX 32

// What a record of @p len bytes takes in NVM3 at most: its data in words and
// a large object header (NVM3's OBJ_LEN_REQ, with the word rounding).
#define NV_STAGE_OBJ(len) ((((len) + 3u) & ~3u) + 8u)

// What a pass's own writes need beyond the trial's records, at their peak:
// the move record, the pack's name, the stage record marked passed and then
// renamed, the trial record marked passed, one record moved beside its
// staged copy, and a margin for the core's own writes meanwhile.
#define NV_STAGE_TRIAL_REC_MAX 128u   // trial_rec_t (bundle_mgr.c) at most
#define NV_STAGE_MARGIN        512u
#define NV_STAGE_RESERVE                                                                            \
  (NV_STAGE_OBJ(NV_STAGE_PACK_MAX) + NV_STAGE_OBJ(NV_STAGE_PACK_MAX) + NV_STAGE_OBJ(NV_STAGE_PACK_MAX + 1u) + \
   NV_STAGE_OBJ(NV_STAGE_PACK_MAX + 1u) + NV_STAGE_OBJ(NV_STAGE_TRIAL_REC_MAX) +                     \
   NV_STAGE_OBJ(NVM3_DEFAULT_MAX_OBJECT_SIZE) + NV_STAGE_MARGIN)

/** The first key of nodescale.nv's records: the pack's own (@p staged false) or
 *  those of an application of another pack on trial. */
uint32_t nv_stage_base(bool staged);

/** The records in [@p base + @p first, + NV_STAGE_CHUNK) into @p keys, at most
 *  NV_STAGE_CHUNK of them. */
size_t nv_stage_enum(uint32_t base, int first, nvm3_ObjectKey_t keys[NV_STAGE_CHUNK]);

/** Every staged record deleted, and the stage record: a trial that ended
 *  without passing. With a move committed, the move is finished instead: its
 *  staged records are the passed pack's. The count deleted. */
uint32_t nv_stage_clear(void);

/** A trial of @p pack starts (the VM task, as the install reports), the
 *  records @p owner's: of another pack, the staging range emptied and named
 *  @p pack's; of the records' own pack, nothing staged. */
void nv_stage_start_trial(const char *pack, const char *owner);

/** Just before the rename of @p pack's pass: its staged records are a passed
 *  trial's, the stage record made if its write at the trial's start was
 *  refused. Nothing if another pack's records are staged, a move is
 *  committed, or it is marked already. False only if NVM3 refused the mark:
 *  then no rename (bundle_mgr_trial_renaming()). */
bool nv_stage_mark_passed(const char *pack);

/** A trial of @p pack that failed, whether or not it was marked: its staged
 *  records are no pass's. Nothing if the staging range is not @p pack's. */
void nv_stage_unmark(const char *pack);

/** The records' owner's nodescale.nv records deleted, dead: a pass of another
 *  pack took effect, and its renamed mark needs their room
 *  (bundle_mgr.c's adopt_pack_of()). Nothing while a move is committed. The
 *  count deleted. */
uint32_t nv_stage_drop_owners(void);

/** A pass of @p pack known to have taken effect (its image renamed, or its
 *  application started installed), marked before its move deletes
 *  anything, so a move refused leaves it waiting, moved in before any
 *  install (bundle_mgr_install_starts()). Written whatever the staging's
 *  earlier marks (refused or not), and as a new stage record when there is
 *  none; nothing when another pack's records are staged or a move is
 *  committed. A pass lost to a reset is not this (nv_stage_unsure()). False
 *  only if NVM3 refused the mark. */
bool nv_stage_mark_renamed(const char *pack);

/** A pass's records staged and not yet moved in, its image known to have
 *  taken effect (nv_stage_mark_renamed()), and its pack. */
bool nv_stage_waiting(char pack[NV_STAGE_PACK_MAX]);

/** A pass marked just before its rename and not known renamed since: a reset
 *  cut it short and the VM never ended it. An application's start settles
 *  it; an install drops its records. */
bool nv_stage_unsure(void);

/** The pack the staging range's records are, marked or not. */
bool nv_stage_staged_pack(char pack[NV_STAGE_PACK_MAX]);

/** Whether an install must wait: a move unfinished, or a pass's records
 *  waiting to move in. A trial would start on them or drop them, or, of
 *  their own pack, write into them and keep what it wrote if it failed. The
 *  VM task makes the move first (bundle_mgr_install_starts()), so only an
 *  NVM3 that refuses it leaves an install waiting. */
bool nv_stage_unsettled(void);

typedef enum {
  NV_STAGE_NOT_MOVED,   // the move could not commit: the trial's records stay staged, the app on them
  NV_STAGE_MOVING,      // committed, not finished: the next start or boot finishes it
  NV_STAGE_MOVED,
} nv_stage_adopt_t;

/** The trial of @p pack passed: the old pack's records go, the staged ones
 *  move in, and NV_KEY_APP_PACK names @p pack. A move of @p pack left
 *  unfinished is finished; another pack's is given up, its records with it
 *  (a rollback past it). Once the move is committed
 *  (NV_STAGE_MOVING or MOVED), the application's records are its own keys,
 *  read through nv_stage_get(). */
nv_stage_adopt_t nv_stage_adopt(const char *pack);

/** At boot, before anything reads a record: a move a reset cut short is
 *  finished. True if there was one. */
bool nv_stage_resume(void);

/** A move committed and not finished. */
bool nv_stage_moving(void);

/** The same, and the pack it moves the records to, which owns them from its
 *  commit on, NV_KEY_APP_PACK still naming the one before. */
bool nv_stage_moving_pack(char pack[NV_STAGE_PACK_MAX]);

typedef enum {
  NV_VIEW_OWN,      // the pack's own records: the owner's application, or its safe hold
  NV_VIEW_STAGED,   // the staging range: the pack whose records it holds (a trial, or a pass not moved in)
  NV_VIEW_NONE,     // nothing: any other, such as a safe hold of another pack
} nv_view_t;

/** Which records nodescale.nv shows the application that runs, of @p pack: the
 *  records are its pack's (@p kept); else the staging range when it is
 *  @p staged's, the pack of the trial or of the pass not yet moved in
 *  (bundle_mgr_trial_pack()), NULL for none; else none. */
nv_view_t nv_stage_view(bool kept, const char *pack, const char *staged);

/** Where nodescale.nv's @p key is (@p staged: the staging range): its record's
 *  NVM3 key in @p at and its length. While a move is unfinished, a record of
 *  the application's own keys wins over a staged one. False if there is
 *  none. */
bool nv_stage_get(bool staged, int key, uint32_t *at, size_t *len);

/** nodescale.nv's @p key written. A staged write that would leave NVM3, once
 *  repacked, less than NV_STAGE_RESERVE fails with
 *  ECODE_NVM3_ERR_STORAGE_FULL. */
Ecode_t nv_stage_put(bool staged, int key, const void *value, size_t len);

/** nodescale.nv's @p key deleted, its staged copy too while a move is
 *  unfinished. */
Ecode_t nv_stage_delete(bool staged, int key);

/** Which of nodescale.nv's keys [@p first, + NV_STAGE_CHUNK) hold a record, as
 *  bits. */
uint32_t nv_stage_present(bool staged, int first);
