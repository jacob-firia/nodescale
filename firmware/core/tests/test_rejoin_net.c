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
#include "rejoin_net.h"

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

// --- the stand-ins: every write a step, and a reset before step s_crash_at.
// OpenThread's dataset write is four (it stores keys by reference): the stored
// network key and PSKc destroyed, the new key imported, the new PSKc imported,
// the rest saved. A reset between them is a torn write.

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

// OpenThread: its stored active dataset, and the key KeyManager holds. A new
// key starts the key sequence over and forgets the neighbors' frame counters
// (KeyManager::SetNetworkKey): counted here as a key change.
static otOperationalDatasetTlvs s_active;
static uint8_t s_key[16];
static int s_key_changes;

#define TLV_PSKC        4U
#define TLV_NETWORK_KEY 5U

// The 16-byte value of the TLV of @p type, or NULL.
static const uint8_t *tlv_of(const otOperationalDatasetTlvs *ds, uint8_t type)
{
  for (unsigned at = 0; at + 2U <= ds->mLength; at += 2U + ds->mTlvs[at + 1U]) {
    if (ds->mTlvs[at] == type && ds->mTlvs[at + 1U] == 16U) {
      return &ds->mTlvs[at + 2U];
    }
  }
  return NULL;
}

static const uint8_t *key_of(const otOperationalDatasetTlvs *ds)
{
  return tlv_of(ds, TLV_NETWORK_KEY);
}

otError otDatasetGetActiveTlvs(otInstance *ot, otOperationalDatasetTlvs *ds)
{
  (void)ot;
  if (s_active.mLength == 0) {
    return OT_ERROR_NOT_FOUND;
  }
  *ds = s_active;
  return OT_ERROR_NONE;
}

otError otDatasetSetActiveTlvs(otInstance *ot, const otOperationalDatasetTlvs *ds)
{
  (void)ot;
  const uint8_t *key = key_of(ds);
  if (key == NULL) {
    return OT_ERROR_INVALID_ARGS;
  }
  // What the next start reads at each point: the earlier dataset with both
  // keys unreadable (zeros here), then with the new network key, then with the
  // new PSKc too, then the new dataset.
  uint8_t *stored_key = (uint8_t *)tlv_of(&s_active, TLV_NETWORK_KEY);
  uint8_t *stored_pskc = (uint8_t *)tlv_of(&s_active, TLV_PSKC);
  const uint8_t *pskc = tlv_of(ds, TLV_PSKC);
  step();
  if (stored_key != NULL) {
    memset(stored_key, 0, 16);
  }
  if (stored_pskc != NULL) {
    memset(stored_pskc, 0, 16);
  }
  step_inside(true);
  if (stored_key != NULL) {
    memcpy(stored_key, key, 16);
  }
  step_inside(true);
  if (stored_pskc != NULL && pskc != NULL) {
    memcpy(stored_pskc, pskc, 16);
  }
  step_inside(true);
  s_active = *ds;
  if (memcmp(key, s_key, sizeof s_key) != 0) {
    memcpy(s_key, key, sizeof s_key);
    s_key_changes++;
  }
  return OT_ERROR_NONE;
}

// At a start, KeyManager takes the stored dataset's key, the counters stored for it.
static void ot_start(void)
{
  const uint8_t *key = key_of(&s_active);
  if (key != NULL) {
    memcpy(s_key, key, sizeof s_key);
  }
}

// NVM3: the one record rejoin_net keeps.
static nvm3_Handle_t s_handle;
nvm3_Handle_t *nvm3_defaultHandle = &s_handle;
static uint8_t s_copy[OT_OPERATIONAL_DATASET_MAX_LENGTH];
static size_t s_copy_len;   // 0: none

Ecode_t nvm3_getObjectInfo(nvm3_Handle_t *h, nvm3_ObjectKey_t key, uint32_t *type, size_t *len)
{
  (void)h;
  assert(key == NV_OLD_NET);
  if (s_copy_len == 0) {
    return ECODE_NVM3_ERR_KEY_NOT_FOUND;
  }
  *type = NVM3_OBJECTTYPE_DATA;
  *len = s_copy_len;
  return ECODE_NVM3_OK;
}

static bool s_copy_unreadable;

Ecode_t nvm3_readData(nvm3_Handle_t *h, nvm3_ObjectKey_t key, void *value, size_t len)
{
  (void)h;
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

static void fresh(void)
{
  dataset(&s_old, 0xFACE, 0x11, "old");
  s_active = s_old;
  ot_start();
  s_copy_len = 0;
  s_key_changes = 0;
  s_step = 0;
  s_torn = false;
  s_copy_unreadable = false;
}

static bool on_old(void)
{
  return s_active.mLength == s_old.mLength && memcmp(s_active.mTlvs, s_old.mTlvs, s_old.mLength) == 0;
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
  CHECK(!on_old() && key_of(&s_active) != NULL && memcmp(key_of(&s_active), key_of(&s_old), 16) == 0);
  if (path == NO_ONE) {
    CHECK(rejoin_net_put_back(NULL));
    return;
  }
  otOperationalDatasetTlvs ds;
  entrusted(&ds);
  CHECK(otDatasetSetActiveTlvs(NULL, &ds) == OT_ERROR_NONE);
  if (path == CONFIRMED) {
    rejoin_net_drop();
  } else {
    CHECK(rejoin_net_put_back(NULL));
  }
}

// The path run with a reset before write @p at (0: none), then a start.
// Returns the writes the path made.
static int reset_at(path_t path, int at)
{
  fresh();
  s_crash_at = at;
  bool reset = setjmp(s_reset) != 0;
  if (!reset) {
    run_path(path);
  }
  int writes = s_step;
  s_crash_at = 0;
  ot_start();
  int resets_before = s_key_changes;
  rejoin_net_boot_t what = rejoin_net_boot(NULL);
  CHECK(what != REJOIN_NET_FAILED);
  // The start never changes the key where the same key was: only a write torn
  // inside OpenThread leaves a key to replace.
  if (!s_torn) {
    CHECK(s_key_changes == resets_before);
  }
  if (path == NO_ONE && !s_torn) {
    CHECK(s_key_changes == 0);   // an ask no one answers never changes the key
  }

  if (what == REJOIN_NET_NEW) {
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

static void test_each_reset(path_t path, int expect_writes)
{
  int writes = reset_at(path, 0);
  CHECK(writes == expect_writes);
  for (int at = 1; at <= writes; at++) {
    (void)reset_at(path, at);
  }
}

static void test_refuses_without_a_network(void)
{
  fresh();
  s_active.mLength = 0;
  CHECK(!rejoin_net_leave(NULL));
  CHECK(s_copy_len == 0 && s_step == 0);
  CHECK(rejoin_net_boot(NULL) == REJOIN_NET_NONE);
}

static void test_never_copies_the_broadcast_pan(void)
{
  // An ask on a dataset already on the broadcast PAN (a copy lost) keeps nothing:
  // the copy would hold no PAN to go back to.
  fresh();
  dataset(&s_active, 0xFFFF, 0x11, "old");
  CHECK(!rejoin_net_leave(NULL));
  CHECK(s_copy_len == 0);
}

static void test_boot_with_no_dataset(void)
{
  // A copy and no dataset at all: the old network goes back.
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  s_active.mLength = 0;
  CHECK(rejoin_net_boot(NULL) == REJOIN_NET_OLD);
  CHECK(on_old() && s_copy_len == 0);
}

static void test_unreadable_copy(void)
{
  // Beside a usable dataset: the dataset as it is, the copy gone.
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  s_copy_unreadable = true;
  CHECK(rejoin_net_boot(NULL) == REJOIN_NET_NONE);
  CHECK(on_old() && s_copy_len == 0);
  // Beside the broadcast PAN: no usable network (the node then joins afresh).
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  s_copy_unreadable = true;
  dataset(&s_active, 0xFFFF, 0x11, "old");
  CHECK(rejoin_net_boot(NULL) == REJOIN_NET_FAILED);
  CHECK(s_copy_len == 0);
}

static void test_torn_old_is_ours(void)
{
  // The old dataset with its key unreadable (a reset inside OpenThread's write
  // of the broadcast PAN): the old network, not a new one.
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  memset((uint8_t *)key_of(&s_active), 0, 16);
  memset((uint8_t *)tlv_of(&s_active, TLV_PSKC), 0, 16);
  CHECK(rejoin_net_boot(NULL) == REJOIN_NET_OLD);
  CHECK(on_old() && s_copy_len == 0);
  // The PSKc alone unreadable (a reset between the two imports).
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  memset((uint8_t *)tlv_of(&s_active, TLV_PSKC), 0, 16);
  CHECK(rejoin_net_boot(NULL) == REJOIN_NET_OLD);
  CHECK(on_old() && s_copy_len == 0);
  // A new network that differs from the old in its key and PAN alone is taken
  // for the old one: a reset while confirming it loses the admission, never
  // the old network.
  fresh();
  memcpy(s_copy, s_old.mTlvs, s_old.mLength);
  s_copy_len = s_old.mLength;
  dataset(&s_active, 0x1234, 0x22, "old");
  memcpy(s_active.mTlvs + 11, s_old.mTlvs + 11, 8);   // the same extended PAN ID (PSKc, key and PAN differ)
  CHECK(rejoin_net_boot(NULL) == REJOIN_NET_OLD);
  CHECK(on_old());
}

int main(void)
{
  // Each OpenThread write is 4 steps.
  test_each_reset(NO_ONE, 1 + 4 + 4 + 1);            // the copy, the broadcast PAN, the old dataset, the delete
  test_each_reset(CONFIRMED, 1 + 4 + 4 + 1);         // the copy, the broadcast PAN, the admission, the delete
  test_each_reset(NEVER_CONFIRMED, 1 + 4 + 4 + 4 + 1);   // ... the admission, the old dataset, the delete
  test_refuses_without_a_network();
  test_unreadable_copy();
  test_torn_old_is_ours();
  test_never_copies_the_broadcast_pan();
  test_boot_with_no_dataset();
  printf("test_rejoin_net: %d checks passed\n", s_checks);
  return 0;
}
