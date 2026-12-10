// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

#include "nv_stage.h"

#include <string.h>

#include "app_log.h"
#include "core_port.h"
#include "log_ring.h"
#include "nv_keys.h"
#include "nvm3_default_config.h"

// What a staged write is weighed against is the room NVM3 has once it
// repacks, not the room unused this moment. NVM3 frees an old copy, or a
// deleted record, only when a repack erases its page, so a store full to the
// reserve shows no room for a rewrite that grows nothing, or for a record
// written back just after its delete, until the repack comes round. Weighed
// on the unused room alone, that write-back is refused and the key lost, and
// nearly every rewrite of a store near full is refused too. Weighed
// on the live records, each takes what its header and data need, it goes
// whenever the records still leave the pass its reserve, and NVM3 repacks
// as its own write needs (a forced repack, as at any store near full). A
// write that would grow the records past the reserve is refused at once,
// with no repack: none could make room for it.
#define NV_STAGE_PAGE_HDR    20u    // NVM3's page header (nvm3_page.h's NVM3_PAGE_HEADER_SIZE)
#define NV_STAGE_PAGE_WASTE  24u    // a page's end NVM3 cannot use, and a split record's second header
#define NV_STAGE_COUNTER     204u   // a counter object's data (nvm3.c's COUNTER_SIZE)

// The move's record: the pack the records become. Before it is written, the
// old pack's records are deleted (they are dead once the trial passed), so
// the move has their room; a reset there leaves no record, and the next
// start adopts again. Once it is written the move is committed: each staged
// record is moved in (written, then its staged copy deleted, so a reset
// leaves it in one place or both, never neither), the pack is named, and the
// record goes. Until then a record the application writes goes to its own
// keys and wins over a staged one (nv_stage_get()). A record NVM3 has no
// room to write beside its staged copy (the store full to within a record,
// which only a trial that filled it can do) is moved the other way, its copy
// deleted first, and written back if the move's write still fails: a reset
// in that one step loses that one record, as does an NVM3 that refuses both
// writes with the delete's room free (an ERROR names it).
typedef struct {
  char pack[NV_STAGE_PACK_MAX];
} nv_move_t;

// Whose records the staging range holds, and whether they passed: 0 not,
// 1 marked just before the rename (a reset may have come before it), 2
// renamed (its image took effect, the move still to make).
typedef struct {
  char pack[NV_STAGE_PACK_MAX];
  uint8_t passed;
} nv_stage_rec_t;

// The core repacks after its commits whenever NVM3 is below its soft
// threshold (runtime/nv_mgr.c), which the repack headroom raises past the
// reserve: so the reserve is mostly unused room already, and a pass's move
// seldom waits on NVM3's own repack.
_Static_assert(NVM3_DEFAULT_REPACK_HEADROOM >= NV_STAGE_RESERVE, "the core's repack keeps the reserve unused");
_Static_assert(sizeof(nv_stage_rec_t) <= NV_STAGE_PACK_MAX + 1u, "the stage record as the reserve counts it");

uint32_t nv_stage_base(bool staged)
{
  return staged ? NV_KEY_APP_STAGE_MIN : NV_KEY_APP_MIN;
}

size_t nv_stage_enum(uint32_t base, int first, nvm3_ObjectKey_t keys[NV_STAGE_CHUNK])
{
  return nvm3_enumObjects(nvm3_defaultHandle, keys, NV_STAGE_CHUNK, base + (uint32_t)first,
                          base + (uint32_t)first + NV_STAGE_CHUNK - 1u);
}

static uint32_t delete_all(uint32_t base)
{
  uint32_t deleted = 0;
  for (int first = 0; first < NV_KEY_APP_COUNT; first += NV_STAGE_CHUNK) {
    nvm3_ObjectKey_t keys[NV_STAGE_CHUNK];
    size_t n = nv_stage_enum(base, first, keys);
    for (size_t i = 0; i < n; i++) {
      deleted += nvm3_deleteObject(nvm3_defaultHandle, keys[i]) == ECODE_NVM3_OK;
    }
  }
  return deleted;
}

static bool exists(uint32_t key, size_t *len)
{
  uint32_t type;
  size_t n;
  return nvm3_getObjectInfo(nvm3_defaultHandle, key, &type, len != NULL ? len : &n) == ECODE_NVM3_OK;
}

static bool read_move(nv_move_t *m)
{
  size_t len;
  if (!exists(NV_KEY_APP_MOVE, &len) || len != sizeof *m ||
      nvm3_readData(nvm3_defaultHandle, NV_KEY_APP_MOVE, m, sizeof *m) != ECODE_NVM3_OK) {
    return false;
  }
  m->pack[sizeof m->pack - 1u] = '\0';
  return true;
}

static bool read_rec(nv_stage_rec_t *r)
{
  size_t len;
  if (!exists(NV_KEY_APP_STAGE, &len) || len != sizeof *r ||
      nvm3_readData(nvm3_defaultHandle, NV_KEY_APP_STAGE, r, sizeof *r) != ECODE_NVM3_OK) {
    return false;
  }
  r->pack[sizeof r->pack - 1u] = '\0';
  return true;
}

bool nv_stage_moving(void)
{
  return exists(NV_KEY_APP_MOVE, NULL);
}

bool nv_stage_moving_pack(char pack[NV_STAGE_PACK_MAX])
{
  nv_move_t m;
  if (!read_move(&m)) {
    return false;
  }
  memcpy(pack, m.pack, sizeof m.pack);
  return true;
}

static bool finish(const nv_move_t *m)
{
  uint8_t buf[NVM3_DEFAULT_MAX_OBJECT_SIZE];
  uint32_t moved = 0;
  for (int first = 0; first < NV_KEY_APP_COUNT; first += NV_STAGE_CHUNK) {
    nvm3_ObjectKey_t keys[NV_STAGE_CHUNK];
    size_t n = nv_stage_enum(NV_KEY_APP_STAGE_MIN, first, keys);
    for (size_t i = 0; i < n; i++) {
      nvm3_ObjectKey_t to = keys[i] - NV_KEY_APP_STAGE_MIN + NV_KEY_APP_MIN;
      size_t len;
      // Moved already, or written by the application since the move began.
      if (!exists(to, NULL)) {
        if (!exists(keys[i], &len) || len > sizeof buf ||
            nvm3_readData(nvm3_defaultHandle, keys[i], buf, len) != ECODE_NVM3_OK) {
          return false;
        }
        Ecode_t ec = nvm3_writeData(nvm3_defaultHandle, to, buf, len);
        if (ec == ECODE_NVM3_ERR_STORAGE_FULL) {
          // Never silent: a reset from here to the write below loses it.
          core_log(APP_LOG_LEVEL_ERROR, "ERROR: NV: nodescale.nv record %lu moved by deleting its staged copy first: no room beside it\n",
                   (unsigned long)(keys[i] - NV_KEY_APP_STAGE_MIN));
        }
        if (ec == ECODE_NVM3_ERR_STORAGE_FULL && nvm3_deleteObject(nvm3_defaultHandle, keys[i]) == ECODE_NVM3_OK) {
          ec = nvm3_writeData(nvm3_defaultHandle, to, buf, len);
          if (ec != ECODE_NVM3_OK &&
              nvm3_writeData(nvm3_defaultHandle, keys[i], buf, len) != ECODE_NVM3_OK) {
            // Back where it was, in the room its delete freed; an NVM3 that
            // refuses that too (a fault, not room) has lost the record, and
            // says which.
            core_log(APP_LOG_LEVEL_ERROR, "ERROR: NV: nodescale.nv record %lu was lost in the move: NVM3 refused it at both keys\n",
                     (unsigned long)(keys[i] - NV_KEY_APP_STAGE_MIN));
          }
        }
        if (ec != ECODE_NVM3_OK) {
          return false;
        }
        moved++;
      }
      (void)nvm3_deleteObject(nvm3_defaultHandle, keys[i]);
    }
  }
  if (nvm3_writeData(nvm3_defaultHandle, NV_KEY_APP_PACK, m->pack, strlen(m->pack)) != ECODE_NVM3_OK) {
    return false;
  }
  (void)nvm3_deleteObject(nvm3_defaultHandle, NV_KEY_APP_STAGE);   // the range holds nobody's now
  (void)nvm3_deleteObject(nvm3_defaultHandle, NV_KEY_APP_MOVE);
  if (moved != 0) {
    app_log_info("NV: %lu nodescale.nv records moved in from the trial\n", (unsigned long)moved);
  }
  return true;
}

uint32_t nv_stage_drop_owners(void)
{
  if (nv_stage_moving()) {
    return 0;   // a committed move's records are the passed pack's already
  }
  return delete_all(NV_KEY_APP_MIN);
}

uint32_t nv_stage_clear(void)
{
  // Staged records a committed move has not moved yet are the passed pack's.
  nv_move_t m;
  if (read_move(&m)) {
    (void)finish(&m);
    return 0;
  }
  uint32_t n = delete_all(NV_KEY_APP_STAGE_MIN);
  (void)nvm3_deleteObject(nvm3_defaultHandle, NV_KEY_APP_STAGE);
  return n;
}

void nv_stage_start_trial(const char *pack, const char *owner)
{
  // A failed trial's records, dead: none names a pack this trial is not.
  (void)nv_stage_clear();
  if (strcmp(pack, owner) == 0) {
    return;   // the records' own pack reads and writes them as they are
  }
  nv_stage_rec_t r;
  memset(&r, 0, sizeof r);
  strncpy(r.pack, pack, sizeof r.pack - 1u);
  if (nvm3_writeData(nvm3_defaultHandle, NV_KEY_APP_STAGE, &r, sizeof r) != ECODE_NVM3_OK) {
    core_log(APP_LOG_LEVEL_ERROR, "ERROR: NV: the trial's staging was not recorded\n");
  }
}

bool nv_stage_mark_passed(const char *pack)
{
  nv_stage_rec_t r;
  if (nv_stage_moving()) {
    return true;   // a committed move: its own record holds the pack
  }
  bool rec = read_rec(&r);
  if (rec && (strcmp(r.pack, pack) != 0 || r.passed != 0)) {
    return true;   // another pack's staging, or marked already
  }
  if (!rec) {
    // The stage record refused at the trial's start: made now.
    memset(&r, 0, sizeof r);
    strncpy(r.pack, pack, sizeof r.pack - 1u);
  }
  r.passed = 1;
  if (nvm3_writeData(nvm3_defaultHandle, NV_KEY_APP_STAGE, &r, sizeof r) != ECODE_NVM3_OK) {
    core_log(APP_LOG_LEVEL_ERROR, "ERROR: NV: the trial's staged records were not marked passed\n");
    return false;
  }
  return true;
}

bool nv_stage_mark_renamed(const char *pack)
{
  // Whatever marks came before (the first refused by a full store, or the
  // stage record itself at the trial's start):
  // the staging is this pack's, or none is anyone's. Another pack's staged
  // records are left to the adopt, which drops them.
  nv_stage_rec_t r;
  if (nv_stage_moving()) {
    return true;   // a committed move: its own record holds the pack
  }
  if (read_rec(&r) && strcmp(r.pack, pack) != 0) {
    return true;
  }
  if (read_rec(&r) && r.passed == 2) {
    return true;
  }
  memset(&r, 0, sizeof r);
  strncpy(r.pack, pack, sizeof r.pack - 1u);
  r.passed = 2;
  if (nvm3_writeData(nvm3_defaultHandle, NV_KEY_APP_STAGE, &r, sizeof r) != ECODE_NVM3_OK) {
    core_log(APP_LOG_LEVEL_ERROR, "ERROR: NV: a passed trial's staged records were not marked renamed\n");
    return false;
  }
  return true;
}

bool nv_stage_staged_pack(char pack[NV_STAGE_PACK_MAX])
{
  nv_stage_rec_t r;
  if (!read_rec(&r)) {
    return false;
  }
  memcpy(pack, r.pack, NV_STAGE_PACK_MAX);
  return true;
}

bool nv_stage_unsure(void)
{
  nv_stage_rec_t r;
  return !nv_stage_moving() && read_rec(&r) && r.passed == 1;
}

void nv_stage_unmark(const char *pack)
{
  nv_stage_rec_t r;
  // Only the first mark: a pass marked renamed took effect whatever the
  // trial's record says (otherwise a reset reads a trial whose pass NVM3
  // refused as failed, unmarks the renamed pass, and the next install drops
  // it).
  if (read_rec(&r) && r.passed == 1 && strcmp(r.pack, pack) == 0) {
    r.passed = 0;
    if (nvm3_writeData(nvm3_defaultHandle, NV_KEY_APP_STAGE, &r, sizeof r) != ECODE_NVM3_OK) {
      core_log(APP_LOG_LEVEL_ERROR, "ERROR: NV: a failed trial's staged records were not unmarked\n");
    }
  }
}

bool nv_stage_waiting(char pack[NV_STAGE_PACK_MAX])
{
  nv_stage_rec_t r;
  if (nv_stage_moving() || !read_rec(&r) || r.passed != 2) {
    return false;
  }
  memcpy(pack, r.pack, NV_STAGE_PACK_MAX);
  return true;
}

bool nv_stage_unsettled(void)
{
  char waiting[NV_STAGE_PACK_MAX];
  return nv_stage_moving() || nv_stage_waiting(waiting);
}

nv_view_t nv_stage_view(bool kept, const char *pack, const char *staged)
{
  if (kept) {
    return NV_VIEW_OWN;
  }
  return staged != NULL && strcmp(staged, pack) == 0 ? NV_VIEW_STAGED : NV_VIEW_NONE;
}

nv_stage_adopt_t nv_stage_adopt(const char *pack)
{
  nv_move_t m;
  bool moving = read_move(&m);
  if (moving && strcmp(m.pack, pack) != 0) {
    // Another pack's move, unfinished: its records, staged or moved, are
    // dead once this pack is adopted (a rollback to the pack before it).
    // Its staged records go first, then the pack it moved to is named, so
    // the owner stays that pack, never this one, until this adopt commits:
    // a reset anywhere here has this pack adopt again at its next start,
    // the old records and sets purged then (bundle_mgr.c's owner rule).
    uint32_t n = delete_all(NV_KEY_APP_STAGE_MIN);
    (void)nvm3_deleteObject(nvm3_defaultHandle, NV_KEY_APP_STAGE);
    if (nvm3_writeData(nvm3_defaultHandle, NV_KEY_APP_PACK, m.pack, strlen(m.pack)) != ECODE_NVM3_OK ||
        nvm3_deleteObject(nvm3_defaultHandle, NV_KEY_APP_MOVE) != ECODE_NVM3_OK) {
      return NV_STAGE_NOT_MOVED;
    }
    app_log_info("NV: pack \"%s\"'s unfinished move given up, %lu staged records deleted\n", m.pack,
                 (unsigned long)n);
    moving = false;
  }
  if (!moving) {
    nv_stage_rec_t r;
    if (read_rec(&r) && strcmp(r.pack, pack) != 0) {
      // Another pack's trial wrote them (one that failed, the node back on
      // no application or on this pack's first start): not this pack's.
      uint32_t d = nv_stage_clear();
      app_log_info("NV: %lu staged records of pack \"%s\" dropped\n", (unsigned long)d, r.pack);
    }
    uint32_t n = delete_all(NV_KEY_APP_MIN);
    if (n != 0) {
      app_log_info("NV: %lu nodescale.nv records of the last pack deleted\n", (unsigned long)n);
    }
    memset(&m, 0, sizeof m);
    strncpy(m.pack, pack, sizeof m.pack - 1u);
    if (nvm3_writeData(nvm3_defaultHandle, NV_KEY_APP_MOVE, &m, sizeof m) != ECODE_NVM3_OK) {
      return NV_STAGE_NOT_MOVED;
    }
  }
  return finish(&m) ? NV_STAGE_MOVED : NV_STAGE_MOVING;
}

bool nv_stage_resume(void)
{
  nv_move_t m;
  if (!read_move(&m)) {
    return false;
  }
  if (!finish(&m)) {
    core_log(APP_LOG_LEVEL_ERROR, "ERROR: NV: the move of the trial's records did not finish\n");
  }
  return true;
}

bool nv_stage_get(bool staged, int key, uint32_t *at, size_t *len)
{
  *at = nv_stage_base(staged) + (uint32_t)key;
  if (exists(*at, len)) {
    return true;
  }
  if (!staged && nv_stage_moving()) {
    *at = NV_KEY_APP_STAGE_MIN + (uint32_t)key;
    return exists(*at, len);
  }
  return false;
}


// The bytes NVM3's records in [@p lo, @p hi] take, every one's (the core's,
// the stack's and nodescale.nv's), each its data in words and a large header:
// what a repack keeps, less at most 4 bytes a record (a small header) and the
// second header of a record split across pages (NV_STAGE_PAGE_WASTE). One
// enumeration when the records fit NV_STAGE_LIVE_KEYS, else ranges halved:
// each call scans NVM3's cache, or its flash once the cache has overflowed.
#define NV_STAGE_LIVE_KEYS 320u
static size_t live_of(const nvm3_ObjectKey_t *keys, size_t n)
{
  size_t bytes = 0;
  for (size_t i = 0; i < n; i++) {
    uint32_t type;
    size_t len;
    if (nvm3_getObjectInfo(nvm3_defaultHandle, keys[i], &type, &len) == ECODE_NVM3_OK) {
      bytes += NV_STAGE_OBJ(type == NVM3_OBJECTTYPE_DATA ? len : NV_STAGE_COUNTER);
    }
  }
  return bytes;
}

static size_t live_in(nvm3_ObjectKey_t lo, nvm3_ObjectKey_t hi)
{
  nvm3_ObjectKey_t keys[NV_STAGE_CHUNK];
  size_t n = nvm3_enumObjects(nvm3_defaultHandle, keys, NV_STAGE_CHUNK, lo, hi);
  if (n == NV_STAGE_CHUNK && hi - lo >= NV_STAGE_CHUNK) {
    nvm3_ObjectKey_t mid = lo + (hi - lo) / 2u;
    return live_in(lo, mid) + live_in(mid + 1u, hi);
  }
  return live_of(keys, n);
}

static size_t live_all(void)
{
  static nvm3_ObjectKey_t keys[NV_STAGE_LIVE_KEYS];   // the VM task's alone
  size_t n = nvm3_enumObjects(nvm3_defaultHandle, keys, NV_STAGE_LIVE_KEYS, 0, NVM3_KEY_MAX);
  if (n < NV_STAGE_LIVE_KEYS) {
    return live_of(keys, n);
  }
  return live_in(0, NVM3_KEY_MAX);
}

// The host tests' own store (no pages: test_nv_stage.c, test_bundle_mgr.c)
// keeps no old copies, so its unused room is all the room it has: a write
// leaves the reserve when that room, less NVM3's own hard threshold
// (availableMemory, given back the largest object's share), and with what
// the rewrite frees, holds it.
static bool room_unpaged(size_t len, size_t old)
{
  nvm3_MemInfo_t mi;
  if (nvm3_getMemInfo(nvm3_defaultHandle, &mi) != ECODE_NVM3_OK) {
    return false;
  }
  size_t give = NVM3_DEFAULT_MAX_OBJECT_SIZE + 8u + (old != 0 ? NV_STAGE_OBJ(old) : 0u);
  return mi.availableMemory + give >= NV_STAGE_OBJ(len) + NV_STAGE_RESERVE;
}

// Whether a staged write of @p len bytes over a record of @p old bytes (0
// for none) leaves the pass its reserve once NVM3 has repacked every old
// copy and deleted record away: its pages' room, less what it keeps for a
// repack (a page, and the pages its largest object can span) and each
// page's waste, holds the live records with this write in place of @p old,
// and the reserve. One reckoning for every write, so a record deleted and
// written back, or rewritten no larger, is taken whenever the records were
// before it (unless others grew meanwhile).
static bool room_for(size_t len, size_t old)
{
  const nvm3_Handle_t *h = nvm3_defaultHandle;
  size_t page = h->halInfo.pageSize;
  if (page == 0) {
    return room_unpaged(len, old);
  }
  size_t room = page - NV_STAGE_PAGE_HDR;
  size_t pages = h->validNvmPageCnt;   // a page NVM3 marked bad holds nothing
  size_t repack = 1u + (NV_STAGE_OBJ(NVM3_DEFAULT_MAX_OBJECT_SIZE - 4u) - 1u) / room + 1u;
  size_t kept = repack * room + pages * NV_STAGE_PAGE_WASTE;
  size_t need = NV_STAGE_OBJ(len) + NV_STAGE_RESERVE;
  size_t freed = old != 0 ? NV_STAGE_OBJ(old) : 0u;
  if (pages * room + freed < kept + need) {
    return false;
  }
  size_t usable = pages * room + freed - kept;   // for the live records and this write's need
  // The written bytes (the pages' room less the unused) hold every live
  // record, so the reckoning below counts at most those and 4 bytes a
  // record: room enough unused settles it without counting.
  size_t written = pages * room - h->unusedNvmSize;
  if (written + 4u * nvm3_enumObjects(nvm3_defaultHandle, NULL, 0, 0, NVM3_KEY_MAX) + need <= usable) {
    return true;
  }
  return live_all() + need <= usable;
}

Ecode_t nv_stage_put(bool staged, int key, const void *value, size_t len)
{
  uint32_t at = nv_stage_base(staged) + (uint32_t)key;
  if (staged) {
    size_t old = 0;
    if (!exists(at, &old)) {
      old = 0;
    }
    if (!room_for(len, old)) {
      return ECODE_NVM3_ERR_STORAGE_FULL;   // the pass's room
    }
  }
  return nvm3_writeData(nvm3_defaultHandle, at, value, len);
}

Ecode_t nv_stage_delete(bool staged, int key)
{
  Ecode_t ec = nvm3_deleteObject(nvm3_defaultHandle, nv_stage_base(staged) + (uint32_t)key);
  if (!staged && nv_stage_moving()) {
    // Or the move would bring the staged one back.
    Ecode_t s = nvm3_deleteObject(nvm3_defaultHandle, NV_KEY_APP_STAGE_MIN + (uint32_t)key);
    if (ec == ECODE_NVM3_ERR_KEY_NOT_FOUND) {
      ec = s;
    }
  }
  return ec;
}

uint32_t nv_stage_present(bool staged, int first)
{
  uint32_t present = 0;
  nvm3_ObjectKey_t keys[NV_STAGE_CHUNK];
  uint32_t base = nv_stage_base(staged);
  size_t n = nv_stage_enum(base, first, keys);
  for (size_t i = 0; i < n; i++) {
    present |= 1u << (keys[i] - base - (uint32_t)first);
  }
  if (!staged && nv_stage_moving()) {
    n = nv_stage_enum(NV_KEY_APP_STAGE_MIN, first, keys);
    for (size_t i = 0; i < n; i++) {
      present |= 1u << (keys[i] - NV_KEY_APP_STAGE_MIN - (uint32_t)first);
    }
  }
  return present;
}
