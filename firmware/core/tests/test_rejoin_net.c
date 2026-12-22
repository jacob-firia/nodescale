// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The old network across an ask to be admitted again (the Thread coprocessor's
// rejoin_net.c), with OpenThread's dataset and NVM3 stood in for, and a reset
// at every write of every path: an ask no one answers, one a commissioner
// answers and the gateway confirms, and one it answers that is never
// confirmed. After each reset the start (rejoin_net_boot) must leave the old
// dataset byte for byte, or a commissioner's new one with the old copy beside
// it; and an ask no one answers must never change the network key, which is
// what would start OpenThread's key sequence over and forget its neighbors'
// frame counters.

#include <assert.h>
#include <setjmp.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "nvm3_default.h"
#include "openthread/dataset.h"
#include "openthread/platform/crypto.h"
#include "rejoin_net.h"

static int s_checks;
static int s_repaired;   // torn writes the repair had work for
#define CHECK(c) do { assert(c); s_checks++; } while (0)

// --- the stand-ins: every write a step, and a reset before step s_crash_at.

static jmp_buf s_reset;
static int s_step;
static int s_crash_at;   // 0: never
static bool s_torn;      // the reset fell inside one of OpenThread's writes

static void step_inside(bool inside)
{
  s_step++;
  if (s_step == s_crash_at) {
    s_torn = inside;
    longjmp(s_reset, 1);
  }
}

static void step(void)
{
  step_inside(false);
}

#define TLV_PSKC        4U
#define TLV_NETWORK_KEY 5U

// The 16-byte value of the TLV of @p type, or NULL.
static uint8_t *tlv_of(const otOperationalDatasetTlvs *ds, uint8_t type)
{
  for (unsigned at = 0; at + 2U <= ds->mLength; at += 2U + ds->mTlvs[at + 1U]) {
    if (ds->mTlvs[at] == type && ds->mTlvs[at + 1U] == 16U) {
      return (uint8_t *)&ds->mTlvs[at + 2U];
    }
  }
  return NULL;
}

static const uint8_t *key_of(const otOperationalDatasetTlvs *ds)
{
  return tlv_of(ds, TLV_NETWORK_KEY);
}

// OpenThread with key references, as it stores the active dataset: its
// settings record (NVM3 0x20100) holds the TLVs with the network key's and
// PSKc's values cleared, and each of the two is a stored key of its own. A
// write is five steps: the two keys destroyed, the new ones imported (one the
// dataset has no TLV for stays gone), the record saved. A reset between them
// is a torn write. KeyManager holds the key in use; a new one starts the key
// sequence over and forgets the neighbors' frame counters (counted here).
#define NV_OT_ACTIVE_DATASET 0x20100U
#define KEY_REF_BASE 0x20003U   // the active network key; the PSKc is one more
static const uint8_t s_pair[2] = { TLV_NETWORK_KEY, TLV_PSKC };
static otOperationalDatasetTlvs s_settings;   // mLength 0: none
static uint8_t s_slot[2][16];
static bool s_has[2];
static uint8_t s_key[16];
static int s_key_changes;
static bool s_hung;   // a start's read found one key held and another not: OpenThread asserts

static void clear_keys(otOperationalDatasetTlvs *ds)
{
  for (unsigned i = 0; i < 2; i++) {
    uint8_t *v = tlv_of(ds, s_pair[i]);
    if (v != NULL) {
      memset(v, 0, 16);
    }
  }
}

otError otDatasetGetActiveTlvs(otInstance *ot, otOperationalDatasetTlvs *ds)
{
  (void)ot;
  if (s_settings.mLength == 0) {
    return OT_ERROR_NOT_FOUND;
  }
  *ds = s_settings;
  for (unsigned i = 0; i < 2; i++) {
    uint8_t *v = tlv_of(ds, s_pair[i]);
    if (v != NULL) {
      assert(s_has[i]);   // after a start, a held TLV's key is always stored
      memcpy(v, s_slot[i], 16);
    }
  }
  return OT_ERROR_NONE;
}

otError otDatasetSetActiveTlvs(otInstance *ot, const otOperationalDatasetTlvs *ds)
{
  (void)ot;
  const uint8_t *key = key_of(ds);
  if (key == NULL) {
    return OT_ERROR_INVALID_ARGS;
  }
  step();
  s_has[0] = false;
  step_inside(true);
  s_has[1] = false;
  for (unsigned i = 0; i < 2; i++) {
    step_inside(true);
    const uint8_t *v = tlv_of(ds, s_pair[i]);
    if (v != NULL) {
      memcpy(s_slot[i], v, 16);
      s_has[i] = true;
    }
  }
  step_inside(true);
  s_settings = *ds;
  clear_keys(&s_settings);
  if (memcmp(key, s_key, sizeof s_key) != 0) {
    memcpy(s_key, key, sizeof s_key);
    s_key_changes++;
  }
  return OT_ERROR_NONE;
}

bool otPlatCryptoHasKey(otCryptoKeyRef ref)
{
  assert(ref == KEY_REF_BASE || ref == KEY_REF_BASE + 1U);
  return s_has[ref - KEY_REF_BASE];
}

otError otPlatCryptoImportKey(otCryptoKeyRef *ref, otCryptoKeyType type, otCryptoKeyAlgorithm alg, int usage,
                              otCryptoKeyStorage storage, const uint8_t *key, size_t len)
{
  // As OpenThread imports the dataset's keys (SaveTlvInSecureStorageAndClearValue).
  assert(type == OT_CRYPTO_KEY_TYPE_RAW && alg == OT_CRYPTO_KEY_ALG_VENDOR && usage == OT_CRYPTO_KEY_USAGE_EXPORT &&
         storage == OT_CRYPTO_KEY_STORAGE_PERSISTENT && len == 16);
  assert(*ref == KEY_REF_BASE || *ref == KEY_REF_BASE + 1U);
  unsigned i = *ref - KEY_REF_BASE;
  assert(!s_has[i]);   // PSA refuses a key id already stored
  step();
  memcpy(s_slot[i], key, 16);
  s_has[i] = true;
  return OT_ERROR_NONE;
}

// A start of the coprocessor: rejoin_net's repair, then the instance, which
// reads the active dataset (EmplaceSecurelyStoredKeys): a key the record holds
// a TLV for and that is not stored makes it import them all again from the
// record (cleared values). In a build with asserts, the import of one still
// stored stops it there (s_hung); in one without (s_release), that import
// fails and the stored key stays. KeyManager then takes the dataset's key.
static bool s_release;

static void ot_start(void)
{
  rejoin_net_repair_keys();
  if (s_settings.mLength == 0) {
    return;
  }
  bool any_has = false;
  bool any_missing = false;
  for (unsigned i = 0; i < 2; i++) {
    if (tlv_of(&s_settings, s_pair[i]) != NULL) {
      any_has = any_has || s_has[i];
      any_missing = any_missing || !s_has[i];
    }
  }
  if (any_has && any_missing && !s_release) {
    s_hung = true;
    return;
  }
  for (unsigned i = 0; i < 2; i++) {
    if (tlv_of(&s_settings, s_pair[i]) != NULL && !s_has[i]) {
      memset(s_slot[i], 0, 16);
      s_has[i] = true;
    }
  }
  otOperationalDatasetTlvs ds;
  (void)otDatasetGetActiveTlvs(NULL, &ds);
  memcpy(s_key, key_of(&ds), sizeof s_key);
}

// NVM3: the copy rejoin_net keeps, and OpenThread's record, which it only reads.
static nvm3_Handle_t s_handle;
nvm3_Handle_t *nvm3_defaultHandle = &s_handle;
static uint8_t s_copy[OT_OPERATIONAL_DATASET_MAX_LENGTH];
static size_t s_copy_len;   // 0: none
static bool s_copy_unreadable;

Ecode_t nvm3_getObjectInfo(nvm3_Handle_t *h, nvm3_ObjectKey_t key, uint32_t *type, size_t *len)
{
  (void)h;
  assert(key == NV_OLD_NET || key == NV_OT_ACTIVE_DATASET);
  size_t n = key == NV_OLD_NET ? s_copy_len : s_settings.mLength;
  if (n == 0) {
    return ECODE_NVM3_ERR_KEY_NOT_FOUND;
  }
  *type = NVM3_OBJECTTYPE_DATA;
  *len = n;
  return ECODE_NVM3_OK;
}

Ecode_t nvm3_readData(nvm3_Handle_t *h, nvm3_ObjectKey_t key, void *value, size_t len)
{
  (void)h;
  if (key == NV_OT_ACTIVE_DATASET) {
    assert(len == s_settings.mLength);
    memcpy(value, s_settings.mTlvs, len);
    return ECODE_NVM3_OK;
  }
  assert(key == NV_OLD_NET && len == s_copy_len);
  if (s_copy_unreadable) {
    return 0xF00Du;
  }
  memcpy(value, s_copy, len);
  return ECODE_NVM3_OK;
}

Ecode_t nvm3_writeData(nvm3_Handle_t *h, nvm3_ObjectKey_t key, const void *value, size_t len)
{
  (void)h;
  assert(key == NV_OLD_NET && len > 0 && len <= sizeof s_copy);
  step();
  memcpy(s_copy, value, len);
  s_copy_len = len;
  return ECODE_NVM3_OK;
}

Ecode_t nvm3_deleteObject(nvm3_Handle_t *h, nvm3_ObjectKey_t key)
{
  (void)h;
  assert(key == NV_OLD_NET);
  if (s_copy_len != 0) {
    step();
    s_copy_len = 0;
  }
  return ECODE_NVM3_OK;
}

// --- the networks

// A full active dataset, as a network's leader gives it: channel, PAN ID,
// extended PAN ID, name, network key, mesh-local prefix, active timestamp.
static void dataset(otOperationalDatasetTlvs *ds, uint16_t pan, uint8_t key_byte, const char *name)
{
  uint8_t *p = ds->mTlvs;
  *p++ = 0; *p++ = 3; *p++ = 0; *p++ = 0; *p++ = 15;                    // channel 15
  *p++ = 1; *p++ = 2; *p++ = (uint8_t)(pan >> 8); *p++ = (uint8_t)pan;   // PAN ID
  *p++ = 2; *p++ = 8; memset(p, 0xE0 | key_byte, 8); p += 8;              // extended PAN ID
  size_t n = strlen(name);
  *p++ = 3; *p++ = (uint8_t)n; memcpy(p, name, n); p += n;               // network name
  *p++ = 4; *p++ = 16; memset(p, key_byte ^ 0x5A, 16); p += 16;          // PSKc
  *p++ = 5; *p++ = 16; memset(p, key_byte, 16); p += 16;                  // network key
  *p++ = 7; *p++ = 8; memset(p, 0xFD, 8); p += 8;                         // mesh-local prefix
  *p++ = 14; *p++ = 8; memset(p, 0, 7); p += 7; *p++ = 1;                 // active timestamp
  ds->mLength = (uint8_t)(p - ds->mTlvs);
}

// What a joiner's admission writes (Joiner Entrust): the new key, and the
// channel and PAN ID it found the commissioner's network on.
static void entrusted(otOperationalDatasetTlvs *ds)
{
  uint8_t *p = ds->mTlvs;
  *p++ = 5; *p++ = 16; memset(p, 0x77, 16); p += 16;
  *p++ = 0; *p++ = 3; *p++ = 0; *p++ = 0; *p++ = 20;
  *p++ = 1; *p++ = 2; *p++ = 0x12; *p++ = 0x34;
  ds->mLength = (uint8_t)(p - ds->mTlvs);
}

static otOperationalDatasetTlvs s_old;

// OpenThread holding @p ds as its active dataset, keys and all, and in use.
static void set_stored(const otOperationalDatasetTlvs *ds)
{
  s_settings = *ds;
  clear_keys(&s_settings);
  for (unsigned i = 0; i < 2; i++) {
    const uint8_t *v = tlv_of(ds, s_pair[i]);
    s_has[i] = v != NULL;
    if (v != NULL) {
      memcpy(s_slot[i], v, 16);
    }
  }
  memcpy(s_key, key_of(ds), sizeof s_key);
}

// The active dataset as OpenThread reads it.
static otOperationalDatasetTlvs active(void)
{
  otOperationalDatasetTlvs ds;
  memset(&ds, 0, sizeof ds);
  (void)otDatasetGetActiveTlvs(NULL, &ds);
  return ds;
}

static void fresh(void)
{
  dataset(&s_old, 0xFACE, 0x11, "old");
  set_stored(&s_old);
  s_hung = false;
  s_copy_len = 0;
  s_key_changes = 0;
  s_step = 0;
  s_torn = false;
  s_copy_unreadable = false;
}

static bool on_old(void)
{
  otOperationalDatasetTlvs ds = active();
  return ds.mLength == s_old.mLength && memcmp(ds.mTlvs, s_old.mTlvs, s_old.mLength) == 0;
}

static bool copy_is_old(void)
{
  return s_copy_len == s_old.mLength && memcmp(s_copy, s_old.mTlvs, s_copy_len) == 0;
}

// The three paths, each a run of writes.
typedef enum { NO_ONE, CONFIRMED, NEVER_CONFIRMED } path_t;

static void run_path(path_t path)
{
  CHECK(rejoin_net_leave(NULL));
  CHECK(copy_is_old());
  CHECK(s_key_changes == 0);   // the broadcast PAN, the same key
  otOperationalDatasetTlvs now = active();
  CHECK(!on_old() && key_of(&now) != NULL && memcmp(key_of(&now), key_of(&s_old), 16) == 0);
  if (path == NO_ONE) {
    CHECK(rejoin_net_put_back(NULL));
    return;
  }
  otOperationalDatasetTlvs ds;
  entrusted(&ds);
  CHECK(otDatasetSetActiveTlvs(NULL, &ds) == OT_ERROR_NONE);
  dataset(&ds, 0x1234, 0x77, "new");   // the leader's full dataset, at the attach
  CHECK(otDatasetSetActiveTlvs(NULL, &ds) == OT_ERROR_NONE);
  if (path == CONFIRMED) {
    rejoin_net_drop();
  } else {
    CHECK(rejoin_net_put_back(NULL));
  }
}

// The path run with a reset before write @p at (0: none), then a start, with
// a reset before step @p repair_at of its key repair (0: none) and another
// start. Returns the writes the path made; @p repairs gets the repair's steps.
static int reset_at(path_t path, int at, int repair_at, int *repairs)
{
  fresh();
  s_crash_at = at;
  bool reset = setjmp(s_reset) != 0;
  if (!reset) {
    run_path(path);
  }
  int writes = s_step;
  bool torn = s_torn;
  s_step = 0;
  s_crash_at = repair_at;
  if (setjmp(s_reset) == 0) {
    ot_start();
  } else {
    s_crash_at = 0;
    ot_start();
  }
  s_crash_at = 0;
  s_torn = torn;
  if (repairs != NULL) {
    *repairs = s_step;
  }
  CHECK(!s_hung);   // the repair leaves no half-stored pair for OpenThread's read
  int resets_before = s_key_changes;
  thread_rejoin_left_t what = rejoin_net_boot(NULL);
  CHECK(what != THREAD_REJOIN_LEFT_FAILED);
  // The start never changes the key where the same key was: only a write torn
  // inside OpenThread leaves a key to replace.
  if (!s_torn) {
    CHECK(s_key_changes == resets_before);
  }
  if (path == NO_ONE && !s_torn) {
    CHECK(s_key_changes == 0);   // an ask no one answers never changes the key
  }

  if (what == THREAD_REJOIN_LEFT_NEW && !s_torn) {
    otOperationalDatasetTlvs now = active();
    CHECK(key_of(&now)[0] == 0x77);   // the commissioner's key, as it gave it
  }
  if (what == THREAD_REJOIN_LEFT_NEW) {
    // Never a torn (zero) key taken for a network. A reset in the put back
    // over the new network, after the old key's import, leaves the new
    // dataset with the old key: unconfirmed, the old network goes back.
    otOperationalDatasetTlvs now = active();
    static const uint8_t zero[16];
    CHECK(memcmp(key_of(&now), zero, 16) != 0);
  }
  if (what == THREAD_REJOIN_LEFT_NEW) {
    // A commissioner's network, with the old copy beside it, as at the admission
    // (or one torn by a reset in the old network's put back over it). Never
    // confirmed, it goes back to the old one.
    CHECK(path != NO_ONE);
    CHECK(copy_is_old());
    CHECK(!on_old());
    CHECK(rejoin_net_put_back(NULL));
    CHECK(on_old() && s_copy_len == 0);
  } else {
    CHECK(s_copy_len == 0);   // nothing left behind
    if (path == CONFIRMED && !reset) {
      CHECK(!on_old());   // the new network, confirmed
    } else {
      CHECK(on_old());    // the old network, byte for byte
    }
  }
  return writes;
}

// A reset before each write, and before each step of the repair that the
// reset's torn write leaves for the start.
static void test_each_reset(path_t path, int expect_writes)
{
  int repairs = 0;
  int writes = reset_at(path, 0, 0, &repairs);
  CHECK(writes == expect_writes && repairs == 0);
  for (int at = 1; at <= writes; at++) {
    (void)reset_at(path, at, 0, &repairs);
    if (repairs > 0) {
      s_repaired++;
    }
    for (int r = 1; r <= repairs; r++) {
      (void)reset_at(path, at, r, NULL);
    }
  }
}

// OpenThread's write of @p ds with a reset before its step @p at.
static void write_reset_at(const otOperationalDatasetTlvs *ds, int at)
{
  s_crash_at = at;
  if (setjmp(s_reset) == 0) {
    (void)otDatasetSetActiveTlvs(NULL, ds);
  }
  s_crash_at = 0;
}

// A leader's update of a settled node's dataset (no ask, no copy), with a
// reset before each of its steps: the start reads the same dataset in either
// build, and a reset between the two keys' imports keeps the network key.
static void test_leader_update(void)
{
  for (int at = 1; at <= 5; at++) {
    otOperationalDatasetTlvs reads[2];
    for (int release = 0; release < 2; release++) {
      fresh();
      bool was = s_release;
      s_release = release != 0;
      otOperationalDatasetTlvs ds = s_old;
      ds.mTlvs[4] = 20;   // channel 20
      write_reset_at(&ds, at);
      ot_start();
      CHECK(!s_hung);
      reads[release] = active();
      CHECK(rejoin_net_boot(NULL) == THREAD_REJOIN_LEFT_NONE);
      s_release = was;
    }
    CHECK(reads[0].mLength == reads[1].mLength && memcmp(reads[0].mTlvs, reads[1].mTlvs, reads[0].mLength) == 0);
    if (at == 4) {   // the network key imported, the PSKc not
      CHECK(key_of(&reads[0])[0] == 0x11);
    }
  }
}

// What a joiner's admission writes holds no PSKc, so OpenThread stores the
// network key alone: the repair leaves it.
static void test_repair_leaves_a_lone_key(void)
{
  fresh();
  otOperationalDatasetTlvs ds;
  entrusted(&ds);
  set_stored(&ds);
  CHECK(s_has[0] && !s_has[1]);
  ot_start();
  CHECK(!s_hung && s_step == 0 && s_has[0]);
  otOperationalDatasetTlvs now = active();
  CHECK(now.mLength == ds.mLength && memcmp(now.mTlvs, ds.mTlvs, ds.mLength) == 0);
}

// A complete pair, and the copy of the old network, are never touched.
static void test_repair_leaves_a_whole_pair(void)
{
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  ot_start();
  CHECK(!s_hung && s_step == 0 && s_has[0] && s_has[1] && on_old() && copy_is_old());
  // The same with only the network key stored and the PSKc's TLV present: the
  // repair imports the PSKc as the record holds it, the key stays, and the
  // copy stays to go back to.
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  s_has[1] = false;
  ot_start();
  CHECK(!s_hung && s_step == 1 && s_has[1] && copy_is_old());
  CHECK(memcmp(s_key, key_of(&s_old), 16) == 0);
  CHECK(rejoin_net_boot(NULL) == THREAD_REJOIN_LEFT_OLD);
  CHECK(on_old() && s_copy_len == 0);
}

static void test_refuses_without_a_network(void)
{
  fresh();
  s_settings.mLength = 0;
  CHECK(!rejoin_net_leave(NULL));
  CHECK(s_copy_len == 0 && s_step == 0);
  CHECK(rejoin_net_boot(NULL) == THREAD_REJOIN_LEFT_NONE);
}

static void test_never_copies_the_broadcast_pan(void)
{
  // An ask on a dataset already on the broadcast PAN (a copy lost) keeps nothing:
  // the copy would hold no PAN to go back to.
  fresh();
  otOperationalDatasetTlvs ds;
  dataset(&ds, 0xFFFF, 0x11, "old");
  set_stored(&ds);
  CHECK(!rejoin_net_leave(NULL));
  CHECK(s_copy_len == 0);
}

static void test_boot_with_no_dataset(void)
{
  // A copy and no dataset at all: the old network goes back.
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  s_settings.mLength = 0;
  CHECK(rejoin_net_boot(NULL) == THREAD_REJOIN_LEFT_OLD);
  CHECK(on_old() && s_copy_len == 0);
}

static void test_unreadable_copy(void)
{
  // Beside a usable dataset: the dataset as it is, the copy gone.
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  s_copy_unreadable = true;
  CHECK(rejoin_net_boot(NULL) == THREAD_REJOIN_LEFT_NONE);
  CHECK(on_old() && s_copy_len == 0);
  // Beside the broadcast PAN: no usable network (the node then joins afresh).
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  s_copy_unreadable = true;
  otOperationalDatasetTlvs ds;
  dataset(&ds, 0xFFFF, 0x11, "old");
  set_stored(&ds);
  CHECK(rejoin_net_boot(NULL) == THREAD_REJOIN_LEFT_FAILED);
  CHECK(s_copy_len == 0);
}

static void test_torn_old_is_ours(void)
{
  // The old dataset with its key unreadable (a reset inside OpenThread's write
  // of the broadcast PAN): the old network, not a new one.
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  memset(s_slot[0], 0, 16);
  memset(s_slot[1], 0, 16);
  CHECK(rejoin_net_boot(NULL) == THREAD_REJOIN_LEFT_OLD);
  CHECK(on_old() && s_copy_len == 0);
  // The PSKc alone unreadable (a reset between the two imports).
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  memset(s_slot[1], 0, 16);
  CHECK(rejoin_net_boot(NULL) == THREAD_REJOIN_LEFT_OLD);
  CHECK(on_old() && s_copy_len == 0);
  // A new network that differs from the old in its key and PAN alone is taken
  // for the old one: a reset while confirming it loses the admission, never
  // the old network.
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  otOperationalDatasetTlvs other;
  dataset(&other, 0x1234, 0x22, "old");
  memcpy(other.mTlvs + 11, s_old.mTlvs + 11, 8);   // the same extended PAN ID (PSKc, key and PAN differ)
  set_stored(&other);
  CHECK(rejoin_net_boot(NULL) == THREAD_REJOIN_LEFT_OLD);
  CHECK(on_old());
}

int main(void)
{
  // Each OpenThread write is 5 steps; each path runs with a start's read as a
  // build with asserts makes it, then as one without.
  for (int release = 0; release < 2; release++) {
    s_release = release != 0;
    test_each_reset(NO_ONE, 1 + 5 + 5 + 1);   // the copy, the broadcast PAN, the old dataset, the delete
    // ... the broadcast PAN, the admission, the leader's dataset, the delete
    test_each_reset(CONFIRMED, 1 + 5 + 5 + 5 + 1);
    // ... the admission, the leader's dataset, the old dataset, the delete
    test_each_reset(NEVER_CONFIRMED, 1 + 5 + 5 + 5 + 5 + 1);
    test_leader_update();
  }
  s_release = false;
  test_refuses_without_a_network();
  test_unreadable_copy();
  test_torn_old_is_ours();
  test_never_copies_the_broadcast_pan();
  test_boot_with_no_dataset();
  test_repair_leaves_a_lone_key();
  test_repair_leaves_a_whole_pair();
  CHECK(s_repaired > 0);
  printf("test_rejoin_net: %d checks passed\n", s_checks);
  return 0;
}
