// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The pass's reserved room (firmware/node/nv_stage.c, NV_STAGE_RESERVE)
// against the SDK's own NVM3 (simplicity_sdk_2026.6.1's nvm3.c, with its
// repack, its object headers and its thresholds), on a RAM flash that clears
// bits as flash does, sized and configured as the reference node's: 40 KB in five
// 8 KB pages, a 200-object cache, 254-byte objects, the image's repack
// headroom.
//
// A trial of another pack writes and rewrites staged records at random, then
// fills the store until NVM3 refuses every write that would grow it; the core
// writes too; then the trial passes, and its
// move commits and moves every record in, byte for byte, with the old pack's
// records many or none (none frees nothing: the worst case). Without the
// reserve (the same writes straight to NVM3), some of those passes cannot
// commit: the control that the reserve is what makes them pass.

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "nvm3.h"
#include "nvm3_default.h"
#include "nvm3_hal.h"
#include "nv_keys.h"
#include "nv_stage.h"
#include "nvm3_default_config.h"

bool core_log_host_seen(const char *text);   // host/core_log_host.c

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

static uint64_t s_now;
uint64_t core_uptime_ms(void)
{
  return s_now;
}

// ------------------------------------------------------------ flash in RAM

#define PAGE 8192u
#define NVM_BYTES NVM3_DEFAULT_NVM_SIZE
static uint32_t s_flash[NVM_BYTES / 4] __attribute__((aligned(PAGE)));

static sl_status_t hal_open(nvm3_HalPtr_t a, size_t n) { (void)a; (void)n; return SL_STATUS_OK; }
static void hal_close(void) {}
static sl_status_t hal_info(nvm3_HalInfo_t *i)
{
  memset(i, 0, sizeof *i);
  i->pageSize = PAGE;
  i->writeSize = 0;      // 32-bit words
  i->memoryMapped = 1;
  return SL_STATUS_OK;
}
static void hal_access(nvm3_HalNvmAccessCode_t c) { (void)c; }
static int s_erases;
static int s_most_erases;   // the most one write at the full store erased
static sl_status_t hal_erase(nvm3_HalPtr_t a)
{
  s_erases++;
  memset(a, 0xFF, PAGE);
  return SL_STATUS_OK;
}
static sl_status_t hal_read(nvm3_HalPtr_t a, void *d, size_t n)
{
  memcpy(d, a, n * 4u);
  return SL_STATUS_OK;
}
static int s_bad_page = -1;   // a page whose next program fails, past its header; -2 once it has
static sl_status_t hal_write(nvm3_HalPtr_t a, void const *s, size_t n)
{
  size_t at = (size_t)((uint8_t *)a - (uint8_t *)s_flash);
  if (s_bad_page >= 0 && at / PAGE == (size_t)s_bad_page && at % PAGE >= 64u) {
    s_bad_page = -2;
    return SL_STATUS_FLASH_PROGRAM_FAILED;
  }
  uint32_t *dst = a;
  const uint32_t *src = s;
  for (size_t i = 0; i < n; i++) {
    dst[i] &= src[i];   // flash clears bits only
  }
  return SL_STATUS_OK;
}
static const nvm3_HalHandle_t k_hal = {hal_open, hal_close, hal_info, hal_access, hal_erase, hal_read, hal_write};

// One task, no interrupts: the locks do nothing (NVM3's own are weak, and
// their critical section is the core's).
void nvm3_lockBegin(void) {}
void nvm3_lockEnd(void) {}
uint32_t CORE_EnterCritical(void);
void CORE_ExitCritical(uint32_t irq);
uint32_t CORE_EnterCritical(void) { return 0; }
void CORE_ExitCritical(uint32_t irq) { (void)irq; }

static nvm3_Handle_t s_handle;
nvm3_Handle_t *nvm3_defaultHandle = &s_handle;
static nvm3_CacheEntry_t s_cache[NVM3_DEFAULT_CACHE_SIZE];

static void fresh(void)
{
  memset(s_flash, 0xFF, sizeof s_flash);
  memset(&s_handle, 0, sizeof s_handle);
  nvm3_Init_t init = {
      .nvmAdr = (nvm3_HalPtr_t)s_flash,
      .nvmSize = NVM_BYTES,
      .cachePtr = s_cache,
      .cacheEntryCount = NVM3_DEFAULT_CACHE_SIZE,
      .maxObjectSize = NVM3_DEFAULT_MAX_OBJECT_SIZE,
      .repackHeadroom = NVM3_DEFAULT_REPACK_HEADROOM,
      .halHandle = &k_hal,
  };
  sl_status_t st = nvm3_open(&s_handle, &init);
  assert(st == SL_STATUS_OK);
}

// -------------------------------------------------------- what is written

// The staged records as the trial last wrote them: what the pass must move.
static uint8_t s_want[NV_KEY_APP_COUNT][NVM3_DEFAULT_MAX_OBJECT_SIZE];
static size_t s_want_len[NV_KEY_APP_COUNT];

static void fill(uint8_t *b, size_t n, unsigned seed)
{
  for (size_t i = 0; i < n; i++) {
    b[i] = (uint8_t)(seed * 131u + i * 7u);
  }
}

static void write(uint32_t key, size_t n, unsigned seed)
{
  uint8_t b[NVM3_DEFAULT_MAX_OBJECT_SIZE];
  fill(b, n, seed);
  sl_status_t st = nvm3_writeData(nvm3_defaultHandle, key, b, n);
  assert(st == SL_STATUS_OK);
}

// The node before the trial: the core's records (as the reference node keeps: the data
// model's and its own, some large), the old pack's nodescale.nv records, @p old
// of them.
static void node(int old)
{
  fresh();
  for (uint32_t k = 0; k < 40; k++) {
    write(NV_KEY_USER_MIN + 0x100 + k, 4 + (k * 13u) % 60, k);
  }
  for (uint32_t k = 0; k < 6; k++) {
    write(NV_KEY_USER_MIN + 0x200 + k, 200 + k * 9, k + 50);
  }
  (void)nvm3_writeData(nvm3_defaultHandle, NV_KEY_APP_PACK, "demo", 4);
  write(NV_KEY_APP_TRIAL, NV_STAGE_TRIAL_REC_MAX, 77);   // the trial's record, live through it
  for (int k = 0; k < old; k++) {
    write(NV_KEY_APP_MIN + (uint32_t)k, 30 + (k * 37u) % 220, (unsigned)k + 90u);
  }
}

// One staged write of @p n bytes to @p key, through nv_stage_put() (@p reserve)
// or straight to NVM3; what the pass must move kept. Whether it was written.
static bool put(bool reserve, int key, size_t n, unsigned seed)
{
  uint8_t b[NVM3_DEFAULT_MAX_OBJECT_SIZE];
  fill(b, n, seed);
  Ecode_t ec = reserve ? nv_stage_put(true, key, b, n)
                       : nvm3_writeData(nvm3_defaultHandle, NV_KEY_APP_STAGE_MIN + (uint32_t)key, b, n);
  if (ec != ECODE_NVM3_OK) {
    assert(ec == ECODE_NVM3_ERR_STORAGE_FULL);
    return false;
  }
  memcpy(s_want[key], b, n);
  s_want_len[key] = n;
  return true;
}

// The core meanwhile: an update of one of its own records.
static void core_write(int i)
{
  uint8_t c[16];
  fill(c, sizeof c, (unsigned)i);
  (void)nvm3_writeData(nvm3_defaultHandle, NV_KEY_USER_MIN + 0x100 + (uint32_t)(i % 40), c, sizeof c);
}

// The trial, over nodescale.nv's first @p keys keys: staged writes and rewrites
// at random, the core's own among them; then the store filled, every write
// growing it (a new record, or one rewritten larger), from the largest
// record to the smallest, until NVM3 refuses a whole sweep of them. The count
// written, and the count refused while filling in @p refused.
static int trial(unsigned seed, bool reserve, int keys, int *refused)
{
  srand(seed);
  memset(s_want_len, 0, sizeof s_want_len);
  nv_stage_start_trial("meter", "demo");
  int written = 0, step = 0;
  for (; step < 600; step++) {
    int key = rand() % keys;
    // Mostly large, so the records outgrow the store; some of any size.
    size_t n = rand() % 4 ? NVM3_DEFAULT_MAX_OBJECT_SIZE - (size_t)(rand() % 64)
                          : 1 + (size_t)(rand() % NVM3_DEFAULT_MAX_OBJECT_SIZE);
    written += put(reserve, key, n, (unsigned)step);
    if (step % 25 == 0) {
      core_write(step);
    }
  }
  static const size_t k_size[] = {NVM3_DEFAULT_MAX_OBJECT_SIZE, 128, 32, 1};
  *refused = 0;
  // Round after round, each past the last refusal's holdoff (a repack may
  // make room again), until a whole round writes nothing: truly full.
  for (bool grew = true; grew;) {
    grew = false;
    s_now += 4000000u;
    for (unsigned z = 0; z < sizeof k_size / sizeof k_size[0]; z++) {
      for (int key = 0; key < keys; key++) {
        if (s_want_len[key] >= k_size[z]) {
          continue;
        }
        step++;
        if (put(reserve, key, k_size[z], (unsigned)step)) {
          written++;
          grew = true;
        } else {
          (*refused)++;
        }
      }
    }
  }
  return written;
}

// An application that writes on at the full store: twenty refusals of a
// record that would grow it erase nothing (no repack could make room), and
// rounds of rewrites of every record are all taken, NVM3 repacking as each
// needs: no one write erases more than NV_RESERVE_ERASES_MAX pages, the
// five less the two NVM3 keeps for its repack. Whether the store filled.
#define NV_RESERVE_ERASES_MAX 3
static bool writes_on(int keys)
{
  int key = 0;
  while (key < keys && s_want_len[key] >= NVM3_DEFAULT_MAX_OBJECT_SIZE) {
    key++;
  }
  if (key == keys || put(true, key, NVM3_DEFAULT_MAX_OBJECT_SIZE, 7u)) {
    return false;   // every key full, or room still: not a full store
  }
  int before = s_erases;
  for (int i = 0; i < 20; i++) {
    CHECK(!put(true, key, NVM3_DEFAULT_MAX_OBJECT_SIZE, 7u));
  }
  CHECK(s_erases == before);
  for (int round = 0; round < 4; round++) {
    for (int k = 0; k < keys; k++) {
      if (s_want_len[k] == 0) {
        continue;
      }
      before = s_erases;
      CHECK(put(true, k, s_want_len[k], 500u + (unsigned)(round * keys + k)));
      s_most_erases = s_erases - before > s_most_erases ? s_erases - before : s_most_erases;
      CHECK(s_erases - before <= NV_RESERVE_ERASES_MAX);
    }
  }
  return true;
}

// The pass's span: the trial record rewritten as it passes, and the core's
// own writes meanwhile, all within the reserve's margin.
static void the_pass_span(void)
{
  write(NV_KEY_APP_TRIAL, NV_STAGE_TRIAL_REC_MAX, 78);
  for (uint32_t k = 0; k < 4; k++) {
    write(NV_KEY_USER_MIN + 0x100 + k, 60, 200 + k);
  }
}

// The pass: marked, then the move. MOVED, with every staged record moved in.
static nv_stage_adopt_t pass(void)
{
  CHECK(nv_stage_mark_passed("meter"));   // refused, the trial would fail with a copy kept (bundle_mgr_trial_renaming())
  the_pass_span();
  CHECK(nv_stage_mark_renamed("meter"));   // as adopt_pack_of() does, before the move
  nv_stage_adopt_t r = nv_stage_adopt("meter");
  if (r != NV_STAGE_MOVED) {
    return r;
  }
  for (int k = 0; k < NV_KEY_APP_COUNT; k++) {
    uint32_t type;
    size_t len;
    bool have = nvm3_getObjectInfo(nvm3_defaultHandle, NV_KEY_APP_MIN + (uint32_t)k, &type, &len) == SL_STATUS_OK;
    CHECK(have == (s_want_len[k] != 0));
    if (have) {
      uint8_t b[NVM3_DEFAULT_MAX_OBJECT_SIZE];
      CHECK(len == s_want_len[k] && nvm3_readData(nvm3_defaultHandle, NV_KEY_APP_MIN + (uint32_t)k, b, len) == SL_STATUS_OK);
      CHECK(memcmp(b, s_want[k], len) == 0);
    }
    CHECK(nvm3_getObjectInfo(nvm3_defaultHandle, NV_KEY_APP_STAGE_MIN + (uint32_t)k, &type, &len) != SL_STATUS_OK);
  }
  char pack[8] = {0};
  CHECK(nvm3_readData(nvm3_defaultHandle, NV_KEY_APP_PACK, pack, 5) == SL_STATUS_OK && strcmp(pack, "meter") == 0);
  CHECK(!nv_stage_moving());
  return r;
}

// A full store whose room is old copies (the core's record rewritten over
// and over after the trial's records): a staged write repacks them back and
// is taken, and the next one after the wait too (five repacks copy only
// 1.3 KB, and a refusal must not stick until a reboot).
// After deletes, the next write takes their room at once.
static void a_full_store_of_old_copies_takes_the_write(void)
{
  node(0);
  memset(s_want_len, 0, sizeof s_want_len);
  nv_stage_start_trial("meter", "demo");
  for (int k = 0; k < 60; k++) {
    if (!put(true, k, 250, (unsigned)k)) {
      break;
    }
  }
  nvm3_MemInfo_t mi;
  for (int i = 0; i < 400; i++) {
    CHECK(nvm3_getMemInfo(nvm3_defaultHandle, &mi) == SL_STATUS_OK);
    if (mi.availableMemory <= 700) {
      break;
    }
    write(NV_KEY_USER_MIN + 0x100, 250, (unsigned)i);
  }
  CHECK(put(true, 100, 250, 1u));
  s_now += 4000000u;
  CHECK(put(true, 101, 250, 2u));
  int k = 102;
  for (;;) {
    s_now += 4000000u;
    if (!put(true, k, 250, (unsigned)k)) {
      break;
    }
    k++;
    CHECK(k < NV_KEY_APP_COUNT);
  }
  CHECK(nv_stage_delete(true, 100) == ECODE_NVM3_OK && nv_stage_delete(true, 101) == ECODE_NVM3_OK);
  CHECK(nv_stage_delete(true, 102) == ECODE_NVM3_OK && nv_stage_delete(true, 103) == ECODE_NVM3_OK);
  CHECK(nv_stage_delete(true, 104) == ECODE_NVM3_OK && nv_stage_delete(true, 105) == ECODE_NVM3_OK);
  s_want_len[100] = s_want_len[101] = s_want_len[102] = s_want_len[103] = s_want_len[104] = s_want_len[105] = 0;
  // The deletes' room is the next write's at once, with no wait.
  CHECK(put(true, k, 250, 3u));
  CHECK(pass() == NV_STAGE_MOVED);
  printf("test_nv_reserve: a full store of old copies took the write, and after deletes the next at once\n");
}

// An application that turns records over at the full store, each past the
// wait: delete one, write a larger one, delete it, write the first again.
// Every write is taken: the repacks never stop part way through a page,
// which shows no room at all, and so never start a holdoff with room there
// (a turn stopped at the call cap would refuse every staged write for the
// holdoff).
static void records_turned_over_at_the_full_store_are_taken(void)
{
  node(0);
  memset(s_want_len, 0, sizeof s_want_len);
  nv_stage_start_trial("meter", "demo");
  int k = 0;
  while (k < NV_KEY_APP_COUNT && put(true, k, 250, (unsigned)k)) {
    k++;
  }
  s_now += 4000000u;
  CHECK(nv_stage_delete(true, 0) == ECODE_NVM3_OK && nv_stage_delete(true, 1) == ECODE_NVM3_OK);
  s_want_len[0] = s_want_len[1] = 0;   // room for the larger of the two turned over
  s_now += 4000000u;
  CHECK(put(true, 0, 180, 5u));
  for (int i = 0; i < 12; i++) {
    s_now += 4000000u;
    CHECK(nv_stage_delete(true, 0) == ECODE_NVM3_OK);
    s_want_len[0] = 0;
    CHECK(put(true, 200, NVM3_DEFAULT_MAX_OBJECT_SIZE, 9u));
    s_now += 4000000u;
    CHECK(nv_stage_delete(true, 200) == ECODE_NVM3_OK);
    s_want_len[200] = 0;
    CHECK(put(true, 0, 180, (unsigned)i + 1000u));
  }
  CHECK(pass() == NV_STAGE_MOVED);
  printf("test_nv_reserve: records turned over at the full store were all taken\n");
}

// An application at the full store that, every ten seconds for a day,
// rewrites a small record (or deletes and writes it again), and tries a
// record that never fits or not. Every rewrite is taken, the refusals repack
// nothing, and the day erases no more than NVM3 alone erases for the same
// writes (a rotation for each rewrite would erase 64,631 pages; repacking and
// waiting takes 22 of the 8,640).
static int a_day(bool raw, bool refused_too, bool delete_too, int *taken)
{
  node(0);
  memset(s_want_len, 0, sizeof s_want_len);
  nv_stage_start_trial("meter", "demo");
  CHECK(put(true, 0, 16, 1u));
  int k = 1;
  while (k < NV_KEY_APP_COUNT - 1 && put(true, k, 250, (unsigned)k)) {
    k++;
  }
  int before = s_erases;
  *taken = 0;
  for (int i = 0; i < 8640; i++) {
    s_now += 10000u;
    if (delete_too) {
      (void)(raw ? nvm3_deleteObject(nvm3_defaultHandle, NV_KEY_APP_STAGE_MIN) : nv_stage_delete(true, 0));
      s_want_len[0] = 0;
    }
    *taken += raw ? put(false, 0, 16, (unsigned)i) : put(true, 0, 16, (unsigned)i);
    if (refused_too) {
      CHECK(!put(true, NV_KEY_APP_COUNT - 1, NVM3_DEFAULT_MAX_OBJECT_SIZE, 7u));
    }
  }
  int erased = s_erases - before;
  if (!raw) {
    CHECK(nv_stage_mark_passed("meter"));   // the reserve keeps the pass's mark after the day
  }
  return erased;
}

static void a_day_at_the_full_store_wears_the_flash_little(void)
{
  for (int d = 0; d < 2; d++) {
    int raw_taken, taken, refused_taken;
    int raw = a_day(true, false, d, &raw_taken);
    int alone = a_day(false, false, d, &taken);
    int with = a_day(false, true, d, &refused_taken);
    CHECK(alone <= raw && with <= raw);
    CHECK(taken == raw_taken && refused_taken == raw_taken);
    printf("test_nv_reserve: a day of rewrites%s at the full store erased %d pages (%d taken), %d with a refused write "
           "beside them (%d taken), NVM3 alone %d (%d taken)\n",
           d ? ", each deleted first," : "", alone, taken, with, refused_taken, raw, raw_taken);
  }
}

// A bench's nvdel run, at the full store and with no time passing:
// the last record deleted and written back at once, twenty rounds of that on
// key 0, then every record rewritten twenty times, every other round deleted
// first. Every write-back is taken and reads back, no key is lost, a new key
// that would grow the records past the reserve is still refused with no
// repack, and the pass moves every record in (the parent refused all but the
// first rewrite until its wait ended, and lost each record it deleted).
static void a_rewrite_never_loses_a_key(void)
{
  for (int old = 0; old < 2; old++) {
    node(old ? 40 : 0);
    memset(s_want_len, 0, sizeof s_want_len);
    nv_stage_start_trial("meter", "demo");
    int n = 0;
    while (n < NV_KEY_APP_COUNT && put(true, n, NVM3_DEFAULT_MAX_OBJECT_SIZE, (unsigned)n)) {
      n++;
    }
    CHECK(n > 0 && n < NV_KEY_APP_COUNT);
    CHECK(nv_stage_delete(true, n - 1) == ECODE_NVM3_OK);
    CHECK(put(true, n - 1, NVM3_DEFAULT_MAX_OBJECT_SIZE, 1u));
    for (int i = 0; i < 20; i++) {
      CHECK(nv_stage_delete(true, 0) == ECODE_NVM3_OK);
      CHECK(put(true, 0, NVM3_DEFAULT_MAX_OBJECT_SIZE, 100u + (unsigned)i));
    }
    int rewrites = 0;
    for (int round = 0; round < 20; round++) {
      for (int k = 0; k < n; k++) {
        if (round % 2) {
          CHECK(nv_stage_delete(true, k) == ECODE_NVM3_OK);
        }
        CHECK(put(true, k, NVM3_DEFAULT_MAX_OBJECT_SIZE, 1000u * (unsigned)round + (unsigned)k));
        uint8_t b[NVM3_DEFAULT_MAX_OBJECT_SIZE];
        CHECK(nvm3_readData(nvm3_defaultHandle, NV_KEY_APP_STAGE_MIN + (uint32_t)k, b, sizeof b) == SL_STATUS_OK);
        CHECK(memcmp(b, s_want[k], sizeof b) == 0);
        rewrites++;
      }
    }
    int before = s_erases;
    CHECK(!put(true, n, NVM3_DEFAULT_MAX_OBJECT_SIZE, 7u));
    CHECK(s_erases == before);
    CHECK(pass() == NV_STAGE_MOVED);
    printf("test_nv_reserve: at the full store (%d records, %s), %d rewrites and write-backs after a delete, "
           "all taken, none lost; a new record still refused\n",
           n, old ? "the old pack's 40 beside them" : "no old pack's", rewrites + 21);
  }
}

// A page NVM3 marked bad (a program failure) holds nothing: the trial still
// stops at the reserve, the core's new record and a straight write still
// fit after it, and the pass moves every record beside its staged copy,
// none by the delete-first fallback (counted by the handle's size, the room
// would be a page too large, the trial would fill past the reserve and all 52
// records would go through the fallback).
static void a_bad_page_keeps_the_reserve(void)
{
  node(0);
  size_t cur = (size_t)((uint8_t *)nvm3_defaultHandle->fifoNextObj - (uint8_t *)s_flash) / PAGE;
  s_bad_page = (int)((cur + 1u) % (NVM_BYTES / PAGE));
  for (int i = 0; i < 400 && s_bad_page != -2; i++) {
    core_write(i);
  }
  CHECK(s_bad_page == -2 && nvm3_defaultHandle->validNvmPageCnt == NVM_BYTES / PAGE - 1u);
  s_bad_page = -1;
  memset(s_want_len, 0, sizeof s_want_len);
  nv_stage_start_trial("meter", "demo");
  int n = 0;
  while (n < NV_KEY_APP_COUNT && put(true, n, NVM3_DEFAULT_MAX_OBJECT_SIZE, (unsigned)n)) {
    n++;
  }
  CHECK(n > 0 && n < NV_KEY_APP_COUNT);
  uint8_t b[NVM3_DEFAULT_MAX_OBJECT_SIZE];
  memset(b, 1, sizeof b);
  CHECK(nvm3_writeData(nvm3_defaultHandle, NV_KEY_APP_STAGE_MIN + 255u, b, sizeof b) == SL_STATUS_OK);   // the reserve held
  CHECK(nvm3_deleteObject(nvm3_defaultHandle, NV_KEY_APP_STAGE_MIN + 255u) == SL_STATUS_OK);
  CHECK(nvm3_writeData(nvm3_defaultHandle, NV_KEY_USER_MIN + 0x300, b, 60) == SL_STATUS_OK);
  CHECK(nvm3_deleteObject(nvm3_defaultHandle, NV_KEY_USER_MIN + 0x300) == SL_STATUS_OK);
  CHECK(pass() == NV_STAGE_MOVED);
  CHECK(!core_log_host_seen("moved by deleting its staged copy first"));
  printf("test_nv_reserve: a bad page (4 of 5 valid): the trial stopped at the reserve after %d records, "
         "and the pass moved them all with no delete-first fallback\n", n);
}

int main(void)
{
  a_bad_page_keeps_the_reserve();
  a_rewrite_never_loses_a_key();
  a_day_at_the_full_store_wears_the_flash_little();
  a_full_store_of_old_copies_takes_the_write();
  records_turned_over_at_the_full_store_are_taken();
  static const int k_old[] = {0, 3, 40};
  int passes = 0, control_failed = 0, min_written = 1 << 30, wore = 0;
  for (unsigned seed = 1; seed <= 12; seed++) {
    // Over 112 keys, the cache holding every object; the last over all
    // 256, past the cache (NVM3 scans then: slower, the same bytes).
    int keys = seed == 12 ? NV_KEY_APP_COUNT : 112;
    for (unsigned o = 0; o < sizeof k_old / sizeof k_old[0]; o++) {
      node(k_old[o]);
      int refused;
      int w = trial(seed, true, keys, &refused);
      CHECK(refused > 0);   // the store filled, not the keys
      wore += writes_on(keys);
      if (getenv("NV_RESERVE_TRACE")) {
        fprintf(stderr, "seed %u old %d keys %d: %d written, %d refused filling\n", seed, k_old[o], keys, w, refused);
      }
      min_written = w < min_written ? w : min_written;
      nvm3_MemInfo_t mi;
      CHECK(nvm3_getMemInfo(nvm3_defaultHandle, &mi) == SL_STATUS_OK);
      CHECK(pass() == NV_STAGE_MOVED);
      passes++;
      // The control: the same trial with no reserve.
      node(k_old[o]);
      int ignored;
      (void)trial(seed, false, keys, &ignored);
      control_failed += nv_stage_adopt("meter") != NV_STAGE_MOVED;
    }
  }
  printf("test_nv_reserve: %d trials filled NVM3 (each %d staged writes or more) and passed, every record moved; "
         "%d of the same with no reserve could not\n",
         passes, min_written, control_failed);
  CHECK(control_failed > 0);   // the reserve is what makes them pass
  CHECK(wore > 0 && s_most_erases > 0);   // the bound met by writes that erased
  printf("test_nv_reserve: %d full stores: 20 refusals erased none; rewrites of every record all taken, "
         "one erasing %d pages at most (bound %d)\n", wore, s_most_erases, NV_RESERVE_ERASES_MAX);
  printf("test_nv_reserve: reserve %u bytes; %d checks passed\n", (unsigned)NV_STAGE_RESERVE, s_checks);
  return 0;
}
