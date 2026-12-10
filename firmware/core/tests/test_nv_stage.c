// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// nodescale.nv's staging for an application of another pack on trial
// (firmware/node/nv_stage.c), against an NVM3 kept in memory that writes each
// record whole or not at all, can be full, and can lose power before any
// write or delete: a rollback leaves the old pack's records byte for byte; a
// pass moves the staged ones in and leaves none of the old; a power loss
// that starts the trial again keeps them; a reset at every step of the move
// resolves, at the next boot or the next adopt, to the store after it; with
// no room to commit the move nothing is lost, and with no room to finish it
// the application's records read as the staged ones until a boot finishes
// it, what the application writes or deletes meanwhile kept.

#include <assert.h>
#include <setjmp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "nv_keys.h"
#include "nv_stage.h"
#include "nvm3_default_config.h"

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

// ------------------------------------------------------------ NVM3 in memory

#define MAX_OBJ 1024
typedef struct {
  uint32_t key;
  size_t len;
  uint8_t data[NVM3_DEFAULT_MAX_OBJECT_SIZE];
} obj_t;
static obj_t s_obj[MAX_OBJ];
static size_t s_n;
static size_t s_room;        // the bytes NVM3 holds, each record's and an 8-byte header
static long s_cut;           // the write or delete at which the power goes, or 0
static long s_ops;
static jmp_buf s_reset;
static uint32_t s_fail_lo, s_fail_hi;   // writes to keys in [lo, hi) find no room, when hi > lo

static nvm3_Handle_t s_handle;
nvm3_Handle_t *nvm3_defaultHandle = &s_handle;

uint64_t core_uptime_ms(void)
{
  return 0;
}

static obj_t *find(uint32_t key)
{
  for (size_t i = 0; i < s_n; i++) {
    if (s_obj[i].key == key) {
      return &s_obj[i];
    }
  }
  return NULL;
}

static size_t used(void)
{
  size_t u = 0;
  for (size_t i = 0; i < s_n; i++) {
    u += s_obj[i].len + 8;
  }
  return u;
}

static void power(void)
{
  if (s_cut && ++s_ops == s_cut) {
    longjmp(s_reset, 1);
  }
}

Ecode_t nvm3_getObjectInfo(nvm3_Handle_t *h, nvm3_ObjectKey_t key, uint32_t *type, size_t *len)
{
  (void)h;
  obj_t *o = find(key);
  if (o == NULL) {
    return ECODE_NVM3_ERR_KEY_NOT_FOUND;
  }
  *type = NVM3_OBJECTTYPE_DATA;
  *len = o->len;
  return ECODE_NVM3_OK;
}

Ecode_t nvm3_readData(nvm3_Handle_t *h, nvm3_ObjectKey_t key, void *value, size_t len)
{
  (void)h;
  obj_t *o = find(key);
  if (o == NULL || len != o->len) {
    return ECODE_NVM3_ERR_KEY_NOT_FOUND;
  }
  memcpy(value, o->data, len);
  return ECODE_NVM3_OK;
}

Ecode_t nvm3_writeData(nvm3_Handle_t *h, nvm3_ObjectKey_t key, const void *value, size_t len)
{
  (void)h;
  power();
  if (key >= s_fail_lo && key < s_fail_hi) {
    return ECODE_NVM3_ERR_STORAGE_FULL;
  }
  obj_t *o = find(key);
  if (used() - (o ? o->len + 8 : 0) + len + 8 > s_room) {
    return ECODE_NVM3_ERR_STORAGE_FULL;
  }
  if (o == NULL) {
    assert(s_n < MAX_OBJ);
    o = &s_obj[s_n++];
    o->key = key;
  }
  memcpy(o->data, value, len);
  o->len = len;
  return ECODE_NVM3_OK;
}

Ecode_t nvm3_deleteObject(nvm3_Handle_t *h, nvm3_ObjectKey_t key)
{
  (void)h;
  power();
  obj_t *o = find(key);
  if (o == NULL) {
    return ECODE_NVM3_ERR_KEY_NOT_FOUND;
  }
  *o = s_obj[--s_n];
  return ECODE_NVM3_OK;
}

// NVM3's room as nv_stage.c reads it: no garbage here, so no repack frees
// any, and the available room is what is unused less the largest object.
Ecode_t nvm3_getMemInfo(nvm3_Handle_t *h, nvm3_MemInfo_t *mem)
{
  (void)h;
  size_t u = used(), hard = NVM3_DEFAULT_MAX_OBJECT_SIZE + 8;
  mem->availableMemory = s_room > u + hard ? s_room - u - hard : 0;
  s_handle.unusedNvmSize = s_room > u ? s_room - u : 0;
  mem->isMemoryLow = 0;
  return ECODE_NVM3_OK;
}

int nvm3_repackNeeded(nvm3_Handle_t *h)
{
  (void)h;
  return 0;
}

Ecode_t nvm3_repack(nvm3_Handle_t *h)
{
  (void)h;
  return ECODE_NVM3_OK;
}

size_t nvm3_enumObjects(nvm3_Handle_t *h, nvm3_ObjectKey_t *keys, size_t n, nvm3_ObjectKey_t min,
                        nvm3_ObjectKey_t max)
{
  (void)h;
  size_t got = 0;
  for (size_t i = s_n; i-- > 0 && got < n;) {   // in no order: from the end
    if (s_obj[i].key >= min && s_obj[i].key <= max) {
      keys[got++] = s_obj[i].key;
    }
  }
  return got;
}

// ------------------------------------------------------------------ stores

typedef struct {
  obj_t obj[MAX_OBJ];
  size_t n;
} snap_t;

static void save(snap_t *s)
{
  memcpy(s->obj, s_obj, sizeof s_obj);
  s->n = s_n;
}

// The records in [base, base + 256), as they would be read at keys 0 to 255.
static bool same_range(uint32_t base, const snap_t *a, uint32_t a_base)
{
  for (uint32_t k = 0; k < NV_KEY_APP_COUNT; k++) {
    obj_t *now = find(base + k);
    const obj_t *was = NULL;
    for (size_t i = 0; i < a->n; i++) {
      if (a->obj[i].key == a_base + k) {
        was = &a->obj[i];
      }
    }
    if ((now == NULL) != (was == NULL) ||
        (now && (now->len != was->len || memcmp(now->data, was->data, now->len) != 0))) {
      return false;
    }
  }
  return true;
}

static size_t count(uint32_t base)
{
  size_t n = 0;
  for (size_t i = 0; i < s_n; i++) {
    n += s_obj[i].key >= base && s_obj[i].key < base + NV_KEY_APP_COUNT;
  }
  return n;
}

static void put(uint32_t key, size_t len, uint8_t fill)
{
  uint8_t b[NVM3_DEFAULT_MAX_OBJECT_SIZE];
  for (size_t i = 0; i < len; i++) {
    b[i] = (uint8_t)(fill + i * 7u);
  }
  assert(nvm3_writeData(NULL, key, b, len) == ECODE_NVM3_OK);
}

static bool pack_is(const char *pack)
{
  obj_t *o = find(NV_KEY_APP_PACK);
  return o && o->len == strlen(pack) && memcmp(o->data, pack, o->len) == 0;
}

// The node as a trial of "meter" over "demo" leaves it: core records, demo's
// nodescale.nv records (some at keys the trial also writes), the trial's staged
// ones.
static void on_trial(size_t room)
{
  s_n = 0;
  s_room = 1u << 20;
  s_cut = s_ops = 0;
  s_fail_lo = s_fail_hi = 0;
  put(NV_KEY_NET_KIND, 1, 1);
  put(NV_KEY_WISUN_NAME, 12, 2);
  assert(nvm3_writeData(NULL, NV_KEY_APP_PACK, "demo", 4) == ECODE_NVM3_OK);
  for (uint32_t k = 0; k < 10; k++) {
    put(NV_KEY_APP_MIN + k * 3u, 20 + k * 20, (uint8_t)(0x40 + k));
  }
  put(NV_KEY_APP_MIN + 255, 254, 0x7F);
  nv_stage_start_trial("meter", "demo");
  for (uint32_t k = 0; k < 6; k++) {
    put(NV_KEY_APP_STAGE_MIN + k * 5u, 10 + k * 40, (uint8_t)(0xA0 + k));
  }
  s_room = room ? room : 1u << 20;
}

// -------------------------------------------------------------------- tests

static void a_rollback_leaves_the_old_packs_records_byte_for_byte(void)
{
  on_trial(0);
  snap_t before;
  save(&before);
  CHECK(nv_stage_clear() == 6);
  CHECK(count(NV_KEY_APP_STAGE_MIN) == 0);
  CHECK(same_range(NV_KEY_APP_MIN, &before, NV_KEY_APP_MIN));
  CHECK(pack_is("demo"));
  CHECK(!nv_stage_resume());
  CHECK(same_range(NV_KEY_APP_MIN, &before, NV_KEY_APP_MIN));
}

static void a_pass_moves_the_staged_ones_in_and_leaves_none_of_the_old(void)
{
  on_trial(0);
  snap_t before;
  save(&before);
  CHECK(nv_stage_adopt("meter") == NV_STAGE_MOVED);
  CHECK(!nv_stage_moving());
  CHECK(same_range(NV_KEY_APP_MIN, &before, NV_KEY_APP_STAGE_MIN));
  CHECK(count(NV_KEY_APP_STAGE_MIN) == 0 && count(NV_KEY_APP_MIN) == 6);
  CHECK(pack_is("meter") && find(NV_KEY_APP_MOVE) == NULL);
  CHECK(find(NV_KEY_NET_KIND) && find(NV_KEY_WISUN_NAME));   // the core's own untouched
  CHECK(!nv_stage_resume());
}

static void a_power_loss_that_starts_the_trial_again_keeps_them(void)
{
  // bundle_mgr.c clears the staging only at a trial's first start, never
  // when a power loss starts it again; a boot with no move touches nothing.
  on_trial(0);
  snap_t before;
  save(&before);
  CHECK(!nv_stage_resume());
  CHECK(same_range(NV_KEY_APP_STAGE_MIN, &before, NV_KEY_APP_STAGE_MIN));
  CHECK(same_range(NV_KEY_APP_MIN, &before, NV_KEY_APP_MIN));
}

// A reset before each write or delete of the move, then the next boot: a
// cut before the move record is written leaves the trial's records staged
// and some of the old pack's deleted (dead: the trial passed), and
// bundle_mgr.c adopts again at the next start of the passed application;
// one after it is finished by the boot. Either way, the store after the move.
static void a_reset_anywhere_in_the_move_resolves(size_t room, const char *what)
{
  snap_t before, after;
  on_trial(room);
  save(&before);
  size_t old = count(NV_KEY_APP_MIN);
  CHECK(nv_stage_adopt("meter") == NV_STAGE_MOVED);
  save(&after);
  long cuts = 0, before_move = 0;
  for (long cut = 1;; cut++) {
    on_trial(room);
    s_cut = cut;
    if (setjmp(s_reset) == 0) {
      (void)nv_stage_adopt("meter");
      s_cut = 0;
      break;   // the move ran whole before the cut
    }
    s_cut = 0;
    cuts++;
    bool resumed = nv_stage_resume();
    if (!resumed) {
      // No move record yet: the trial's records as they were, the pack the old.
      CHECK(same_range(NV_KEY_APP_STAGE_MIN, &before, NV_KEY_APP_STAGE_MIN));
      CHECK(pack_is("demo"));
      before_move++;
      CHECK(nv_stage_adopt("meter") == NV_STAGE_MOVED);
    }
    CHECK(same_range(NV_KEY_APP_MIN, &after, NV_KEY_APP_MIN));
    CHECK(count(NV_KEY_APP_STAGE_MIN) == 0 && pack_is("meter") && find(NV_KEY_APP_MOVE) == NULL);
  }
  // The old records' deletes and the move record's write come before the move.
  CHECK(cuts > 20 && before_move == (long)old + 1);
  printf("test_nv_stage: %s: a reset at each of %ld steps of the move resolves\n", what, cuts);
}

// No room for the move record even with the old pack's records gone: nothing
// is committed, the trial's records stay staged for the application, a boot
// changes nothing, and the next adopt with room moves every one.
static void no_room_to_commit_the_move_loses_nothing(void)
{
  on_trial(0);
  for (uint32_t k = 0; k < NV_KEY_APP_COUNT; k++) {
    (void)nvm3_deleteObject(NULL, NV_KEY_APP_MIN + k);
  }
  snap_t staged;
  save(&staged);
  s_room = used() + 20;
  CHECK(nv_stage_adopt("meter") == NV_STAGE_NOT_MOVED);
  CHECK(!nv_stage_moving() && pack_is("demo"));
  CHECK(same_range(NV_KEY_APP_STAGE_MIN, &staged, NV_KEY_APP_STAGE_MIN));
  CHECK(!nv_stage_resume());
  CHECK(same_range(NV_KEY_APP_STAGE_MIN, &staged, NV_KEY_APP_STAGE_MIN));
  s_room = 1u << 20;
  CHECK(nv_stage_adopt("meter") == NV_STAGE_MOVED);
  CHECK(same_range(NV_KEY_APP_MIN, &staged, NV_KEY_APP_STAGE_MIN) && pack_is("meter"));
}

// The move committed, and no record would move (every write to the
// application's keys fails): each staged one is where it was, written back
// after the delete that tried to make room. Meanwhile the application reads
// them as its own, its writes and deletes win, a clear finishes the move
// instead of dropping them, and the next boot finishes it.
static void a_move_left_unfinished_reads_through_and_finishes_at_boot(void)
{
  on_trial(0);
  snap_t staged;
  save(&staged);
  s_fail_lo = NV_KEY_APP_MIN;
  s_fail_hi = NV_KEY_APP_MIN + NV_KEY_APP_COUNT;
  CHECK(nv_stage_adopt("meter") == NV_STAGE_MOVING);
  CHECK(nv_stage_moving() && pack_is("demo") && count(NV_KEY_APP_MIN) == 0);
  CHECK(same_range(NV_KEY_APP_STAGE_MIN, &staged, NV_KEY_APP_STAGE_MIN));
  CHECK(nv_stage_clear() == 0);   // tries to finish, and fails the same way
  CHECK(same_range(NV_KEY_APP_STAGE_MIN, &staged, NV_KEY_APP_STAGE_MIN));
  s_fail_lo = s_fail_hi = 0;

  // The application, as nodescale.nv sees it: keys 0, 5, 10, 15, 20, 25 staged.
  uint32_t at;
  size_t len;
  CHECK(nv_stage_present(false, 0) == (1u << 0 | 1u << 5 | 1u << 10 | 1u << 15 | 1u << 20 | 1u << 25));
  CHECK(nv_stage_get(false, 10, &at, &len) && at == NV_KEY_APP_STAGE_MIN + 10 && len == 90);
  CHECK(!nv_stage_get(false, 11, &at, &len));
  put(NV_KEY_APP_MIN + 0, 3, 0x11);     // a write replaces the staged key 0
  put(NV_KEY_APP_MIN + 40, 4, 0x22);    // and a new key
  CHECK(nv_stage_get(false, 0, &at, &len) && at == NV_KEY_APP_MIN && len == 3);
  CHECK(nv_stage_delete(false, 5) == ECODE_NVM3_OK);
  CHECK(!nv_stage_get(false, 5, &at, &len));
  CHECK(nv_stage_delete(false, 7) == ECODE_NVM3_ERR_KEY_NOT_FOUND);
  CHECK(nv_stage_present(false, 0) == (1u << 0 | 1u << 10 | 1u << 15 | 1u << 20 | 1u << 25));
  CHECK(nv_stage_present(false, 32) == 1u << 8);

  CHECK(nv_stage_resume());
  CHECK(!nv_stage_moving() && pack_is("meter") && count(NV_KEY_APP_STAGE_MIN) == 0);
  CHECK(find(NV_KEY_APP_MIN + 0)->len == 3 && find(NV_KEY_APP_MIN + 40)->len == 4);
  CHECK(find(NV_KEY_APP_MIN + 5) == NULL);
  for (uint32_t k = 10; k <= 25; k += 5) {
    const obj_t *was = NULL;
    for (size_t i = 0; i < staged.n; i++) {
      was = staged.obj[i].key == NV_KEY_APP_STAGE_MIN + k ? &staged.obj[i] : was;
    }
    obj_t *now = find(NV_KEY_APP_MIN + k);
    CHECK(now && now->len == was->len && memcmp(now->data, was->data, now->len) == 0);
  }
  CHECK(count(NV_KEY_APP_MIN) == 6);
}

bool core_log_host_seen(const char *text);   // host/core_log_host.c

// The move committed, and NVM3 refusing every record in both ranges with
// room to spare (a fault, not a full store: the harness's refuse range): the
// first record the move reaches is written nowhere, deleted to make room,
// and refused again at its staged key, so it is lost without a reset. The
// ERROR names it; the others stay staged, read through as the application's,
// and the next boot moves them in.
static void a_write_back_refused_after_its_delete_loses_one_record_and_says_so(void)
{
  on_trial(0);
  snap_t staged;
  save(&staged);
  s_fail_lo = NV_KEY_APP_MIN;
  s_fail_hi = NV_KEY_APP_STAGE_MIN + NV_KEY_APP_COUNT;
  CHECK(nv_stage_adopt("meter") == NV_STAGE_MOVING);
  s_fail_lo = s_fail_hi = 0;
  CHECK(count(NV_KEY_APP_STAGE_MIN) == 5 && count(NV_KEY_APP_MIN) == 0);
  uint32_t lost = NV_KEY_APP_COUNT;
  for (uint32_t k = 0; k < NV_KEY_APP_COUNT; k++) {
    bool was = false;
    for (size_t i = 0; i < staged.n; i++) {
      was |= staged.obj[i].key == NV_KEY_APP_STAGE_MIN + k;
    }
    if (was && find(NV_KEY_APP_STAGE_MIN + k) == NULL) {
      lost = k;
    }
  }
  CHECK(lost < NV_KEY_APP_COUNT);
  char line[96];
  (void)snprintf(line, sizeof line, "ERROR: NV: nodescale.nv record %lu was lost in the move", (unsigned long)lost);
  CHECK(core_log_host_seen(line));
  CHECK(nv_stage_resume());
  CHECK(!nv_stage_moving() && pack_is("meter") && count(NV_KEY_APP_MIN) == 5 && count(NV_KEY_APP_STAGE_MIN) == 0);
  CHECK(find(NV_KEY_APP_MIN + lost) == NULL);
}

// A clear (a new trial's start, or the installed pack's next start) with a
// move committed finishes the move: those staged records are the passed
// pack's, not a failed trial's.
static void a_clear_with_a_move_committed_finishes_it(void)
{
  on_trial(0);
  snap_t staged;
  save(&staged);
  s_fail_lo = NV_KEY_APP_PACK;
  s_fail_hi = NV_KEY_APP_PACK + 1;   // the move's last write
  CHECK(nv_stage_adopt("meter") == NV_STAGE_MOVING);
  CHECK(count(NV_KEY_APP_STAGE_MIN) == 0 && nv_stage_moving());
  s_fail_lo = s_fail_hi = 0;
  CHECK(nv_stage_clear() == 0);
  CHECK(!nv_stage_moving() && pack_is("meter"));
  CHECK(same_range(NV_KEY_APP_MIN, &staged, NV_KEY_APP_STAGE_MIN));
}

// Full: the trial's writes fail once NVM3 has no room (nodescale.nv's put()
// raises EIO), the old pack's records untouched; and a move with room for
// no record beside its staged copy still moves every one.
static void a_full_store(void)
{
  on_trial(0);
  size_t u = used();
  s_room = u + 100;
  uint8_t b[254] = {0};
  CHECK(nvm3_writeData(NULL, NV_KEY_APP_STAGE_MIN + 100, b, 254) == ECODE_NVM3_ERR_STORAGE_FULL);
  CHECK(count(NV_KEY_APP_MIN) == 11);
  // No old records to free: the move has no room beside the staged copies.
  on_trial(0);
  for (uint32_t k = 0; k < NV_KEY_APP_COUNT; k++) {
    (void)nvm3_deleteObject(NULL, NV_KEY_APP_MIN + k);
  }
  snap_t staged;
  save(&staged);
  // Room for the move's own record and the pack's name one byte longer, and
  // for no staged record beside its copy (the smallest staged one is 10 bytes
  // and 8 of header).
  s_room = used() + 8 + 32 + 9;
  CHECK(nv_stage_adopt("meter") == NV_STAGE_MOVED);
  CHECK(same_range(NV_KEY_APP_MIN, &staged, NV_KEY_APP_STAGE_MIN) && count(NV_KEY_APP_STAGE_MIN) == 0);
}

// What bundle_mgr.c does as @p pack's application starts (installed, not on
// trial): the owner is a pending move's pack, else NV_KEY_APP_PACK's; not the
// owner, it purges the last pack's sets and then adopts; the owner, it
// clears. True if it adopted.
static bool app_starts(const char *pack)
{
  char owner[NV_STAGE_PACK_MAX] = {0};
  if (!nv_stage_moving_pack(owner)) {
    obj_t *o = find(NV_KEY_APP_PACK);
    if (o != NULL && o->len < sizeof owner) {
      memcpy(owner, o->data, o->len);
    }
  }
  if (strcmp(owner, pack) != 0) {
    CHECK(nv_stage_adopt(pack) == NV_STAGE_MOVED);
    return true;
  }
  (void)nv_stage_clear();
  return false;
}

// "meter"'s move committed and unfinished (its pack's name not written).
static void meter_left_moving(void)
{
  on_trial(0);
  s_fail_lo = NV_KEY_APP_PACK;
  s_fail_hi = NV_KEY_APP_PACK + 1;
  assert(nv_stage_adopt("meter") == NV_STAGE_MOVING);
  s_fail_lo = s_fail_hi = 0;
  put(NV_KEY_APP_STAGE_MIN + 3, 9, 0x33);   // a staged record the move has not reached (as if)
}

// The move is meter's: its pack owns the records from the commit on, though
// NV_KEY_APP_PACK still names demo (bundle_mgr.c takes the owner from it).
// Adopting another pack (a rollback past meter to demo) gives meter's move
// up with all its records, staged or moved, and starts demo afresh, never
// handing it meter's: at every step a reset may cut it, the next boot and
// adopt land the same.
static void a_move_belongs_to_its_pack(void)
{
  char pack[NV_STAGE_PACK_MAX];
  meter_left_moving();
  CHECK(nv_stage_moving_pack(pack) && strcmp(pack, "meter") == 0 && pack_is("demo"));
  CHECK(nv_stage_adopt("demo") == NV_STAGE_MOVED);
  CHECK(!nv_stage_moving_pack(pack) && pack_is("demo"));
  CHECK(count(NV_KEY_APP_STAGE_MIN) == 0 && count(NV_KEY_APP_MIN) == 0);
  long cuts = 0;
  for (long cut = 1;; cut++) {
    meter_left_moving();
    s_cut = cut;
    s_ops = 0;
    if (setjmp(s_reset) == 0) {
      (void)nv_stage_adopt("demo");
      s_cut = 0;
      break;
    }
    s_cut = 0;
    cuts++;
    // The next boot, then demo's start by bundle_mgr.c's rule. Until demo's
    // own move record commits, the owner must stay meter, so demo adopts
    // again, never taken for the owner with meter's records left (a give-up
    // that deletes meter's move before naming meter would do that). After it, demo is the owner, its sets purged already.
    char moving[NV_STAGE_PACK_MAX];
    bool committed = nv_stage_moving_pack(moving) && strcmp(moving, "demo") == 0;
    (void)nv_stage_resume();
    CHECK(app_starts("demo") || committed);
    CHECK(count(NV_KEY_APP_STAGE_MIN) == 0 && count(NV_KEY_APP_MIN) == 0 && pack_is("demo"));
    CHECK(!nv_stage_moving());
    CHECK(!app_starts("demo"));   // and settled: the next start is the owner's
  }
  CHECK(cuts > 3);
  printf("test_nv_stage: another pack's adopt over an unfinished move: a reset at each of %ld steps resolves\n",
         cuts);
}

// Which records nodescale.nv shows: the records' own pack, its own; the pack
// whose records the staging range holds (a trial, or a pass not moved in),
// those, its safe hold too; any other, such as a safe hold of another pack,
// none (otherwise such a hold reads and writes the staging range, and the
// passed pack's own hold is shown none).
static void the_view_follows_whose_records_are_staged(void)
{
  on_trial(0);
  char staged[NV_STAGE_PACK_MAX];
  CHECK(nv_stage_staged_pack(staged) && strcmp(staged, "meter") == 0);   // bundle_mgr_trial_pack()'s fallback
  CHECK(nv_stage_view(true, "demo", staged) == NV_VIEW_OWN);
  CHECK(nv_stage_view(false, "meter", staged) == NV_VIEW_STAGED);      // meter on trial, its hold, or not moved in
  CHECK(nv_stage_view(false, "envsensor", staged) == NV_VIEW_NONE);    // another pack's hold
  CHECK(nv_stage_view(false, "meter", NULL) == NV_VIEW_NONE);          // no trial, nothing staged
}

// A pass whose move cannot commit (an NVM3 fault: the backstop; for room,
// unreachable while the reserve holds) keeps its records meter's: meter and
// its hold read them, and every install waits, meter's own too (its trial
// would write into them and keep what it wrote if it failed), and
// the VM task moves them in first, which this adopt stands for
// (bundle_mgr_install_starts()).
static void a_pass_not_moved_in_stays_its_packs(void)
{
  on_trial(0);
  for (uint32_t k = 0; k < NV_KEY_APP_COUNT; k++) {
    (void)nvm3_deleteObject(NULL, NV_KEY_APP_MIN + k);
  }
  char waiting[NV_STAGE_PACK_MAX];
  CHECK(!nv_stage_unsettled() && !nv_stage_waiting(waiting));   // a trial only: an install drops it, as a failure would
  nv_stage_mark_passed("envsensor");                               // another pack's pass marks nothing
  CHECK(!nv_stage_unsettled());
  nv_stage_mark_passed("meter");
  snap_t staged;
  save(&staged);
  s_room = used() + 20;
  CHECK(nv_stage_adopt("meter") == NV_STAGE_NOT_MOVED);
  CHECK(nv_stage_view(false, "meter", "meter") == NV_VIEW_STAGED);
  // Marked only: not known renamed (a lost pass), so nothing waits on it.
  CHECK(nv_stage_unsure() && !nv_stage_waiting(waiting) && !nv_stage_unsettled());
  char passed[NV_STAGE_PACK_MAX];
  CHECK(nv_stage_staged_pack(passed) && strcmp(passed, "meter") == 0);
  nv_stage_mark_renamed("envsensor");   // another pack's marks nothing
  CHECK(nv_stage_unsure());
  nv_stage_mark_renamed("meter");       // as adopt_pack_of() does at the refusal
  CHECK(!nv_stage_unsure() && nv_stage_waiting(waiting) && strcmp(waiting, "meter") == 0);
  CHECK(nv_stage_unsettled());   // until the VM task moves them in, before any install
  s_room = 1u << 20;
  CHECK(nv_stage_adopt("meter") == NV_STAGE_MOVED);
  CHECK(same_range(NV_KEY_APP_MIN, &staged, NV_KEY_APP_STAGE_MIN) && pack_is("meter"));
  CHECK(find(NV_KEY_APP_STAGE) == NULL && !nv_stage_unsettled());
  // A failed trial's records: the next trial of another pack starts empty.
  on_trial(0);
  nv_stage_start_trial("envsensor", "demo");
  CHECK(count(NV_KEY_APP_STAGE_MIN) == 0 && nv_stage_view(false, "envsensor", "envsensor") == NV_VIEW_STAGED);
  char now[NV_STAGE_PACK_MAX];
  CHECK(nv_stage_staged_pack(now) && strcmp(now, "envsensor") == 0);
}

// A trial of the records' own pack stages nothing, so its pass leaves
// nothing marked to hold installs up (an upgrade's passed stage record would
// refuse every other pack until a VM start);
// and it drops what a failed trial of another pack left, so no stale stage
// record names the trial's pack for it (bundle_mgr.c's trial_pack()).
static void an_upgrade_of_the_owner_stages_nothing(void)
{
  on_trial(0);   // meter's trial, failed: its records left staged
  CHECK(count(NV_KEY_APP_STAGE_MIN) != 0);
  nv_stage_start_trial("demo", "demo");
  char p[NV_STAGE_PACK_MAX];
  CHECK(count(NV_KEY_APP_STAGE_MIN) == 0 && !nv_stage_staged_pack(p));
  CHECK(!nv_stage_unsettled());   // its pass marks nothing: bundle_mgr.c marks only another pack's
  CHECK(nv_stage_mark_passed("meter") && nv_stage_staged_pack(p) && strcmp(p, "meter") == 0);
  CHECK(nv_stage_unsure());       // a stage record refused at the start, made by the mark
  nv_stage_clear();
  nv_stage_start_trial("", "");   // a bundle with no pack on a fresh node
  CHECK(!nv_stage_unsettled());
}

// A trial that fails after its first mark (a rename that failed, a reset
// before the trial record said so) is no pass: unmarked, it holds no install
// up and is no lost pass, and the next trial drops its records (otherwise,
// back on the old pack's hold, only the failed pack could install). A pass
// marked renamed took effect, so no failure unmarks it (a reset that read a
// refused pass as failed would unmark it, and the next install drop it).
static void a_trial_failed_after_its_mark_holds_nothing_up(void)
{
  on_trial(0);
  nv_stage_mark_passed("meter");
  CHECK(nv_stage_unsure());
  nv_stage_unmark("envsensor");   // another pack's trial unmarks nothing
  CHECK(nv_stage_unsure());
  nv_stage_unmark("meter");
  CHECK(!nv_stage_unsettled() && !nv_stage_unsure());
  nv_stage_mark_passed("meter");
  CHECK(nv_stage_mark_renamed("meter"));
  nv_stage_unmark("meter");
  char waiting[NV_STAGE_PACK_MAX];
  CHECK(nv_stage_waiting(waiting) && strcmp(waiting, "meter") == 0);
  nv_stage_clear();
  CHECK(!nv_stage_unsettled());
  CHECK(nv_stage_view(true, "demo", NULL) == NV_VIEW_OWN);   // the old pack's hold
  nv_stage_start_trial("envsensor", "demo");
  CHECK(count(NV_KEY_APP_STAGE_MIN) == 0);
}

// An adopt of a pack the staged records are not (another pack's trial that
// failed, the node back on no application or this pack's first start)
// moves none of them in: they are dropped.
static void an_adopt_moves_in_only_its_own_packs_records(void)
{
  on_trial(0);
  CHECK(nv_stage_adopt("envsensor") == NV_STAGE_MOVED);
  CHECK(count(NV_KEY_APP_MIN) == 0 && count(NV_KEY_APP_STAGE_MIN) == 0 && pack_is("envsensor"));
  CHECK(find(NV_KEY_APP_STAGE) == NULL);
}

// The reserve, on this model of NVM3's room: staged writes until one is
// refused, and the pass still commits and moves every one, with the old
// pack's records none to free (the worst case). core/tests/test_nv_reserve.c
// proves it against the SDK's NVM3 itself.
static void a_trial_that_fills_the_store_still_passes(void)
{
  on_trial(0);
  for (uint32_t k = 0; k < NV_KEY_APP_COUNT; k++) {
    (void)nvm3_deleteObject(NULL, NV_KEY_APP_MIN + k);
  }
  s_room = used() + 6000;
  uint8_t b[NVM3_DEFAULT_MAX_OBJECT_SIZE];
  memset(b, 0x5A, sizeof b);
  int k = 100, refused = 0;
  for (; k < NV_KEY_APP_COUNT && !refused; k++) {
    Ecode_t ec = nv_stage_put(true, k, b, sizeof b);
    refused = ec == ECODE_NVM3_ERR_STORAGE_FULL;
    CHECK(ec == ECODE_NVM3_OK || refused);
  }
  CHECK(refused && k > 110);
  CHECK(nv_stage_put(false, 7, b, 4) == ECODE_NVM3_OK);   // the reserve is the trial's, not the owner's
  (void)nvm3_deleteObject(NULL, NV_KEY_APP_MIN + 7);
  nv_stage_mark_passed("meter");
  snap_t staged;
  save(&staged);
  CHECK(nv_stage_adopt("meter") == NV_STAGE_MOVED);
  CHECK(same_range(NV_KEY_APP_MIN, &staged, NV_KEY_APP_STAGE_MIN) && count(NV_KEY_APP_STAGE_MIN) == 0);
}

int main(void)
{
  a_rollback_leaves_the_old_packs_records_byte_for_byte();
  a_pass_moves_the_staged_ones_in_and_leaves_none_of_the_old();
  a_power_loss_that_starts_the_trial_again_keeps_them();
  a_reset_anywhere_in_the_move_resolves(0, "room to spare");
  a_full_store();
  no_room_to_commit_the_move_loses_nothing();
  a_move_left_unfinished_reads_through_and_finishes_at_boot();
  a_clear_with_a_move_committed_finishes_it();
  a_write_back_refused_after_its_delete_loses_one_record_and_says_so();
  a_move_belongs_to_its_pack();
  the_view_follows_whose_records_are_staged();
  a_pass_not_moved_in_stays_its_packs();
  an_upgrade_of_the_owner_stages_nothing();
  a_trial_failed_after_its_mark_holds_nothing_up();
  an_adopt_moves_in_only_its_own_packs_records();
  a_trial_that_fills_the_store_still_passes();
  printf("test_nv_stage: %d checks passed\n", s_checks);
  return 0;
}
