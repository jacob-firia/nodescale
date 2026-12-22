// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

#include "rejoin_net.h"

#include <stdint.h>
#include <string.h>

#include <openthread/dataset.h>

#include "nvm3_default.h"
#include "secure_zero.h"

// MeshCoP TLV types (Thread 1.4, 8.10.1): an operational dataset is a run of
// type, length, value; a dataset is at most 254 bytes, so no TLV uses the
// extended length.
#define TLV_PAN_ID       1U
#define TLV_PSKC         4U
#define TLV_NETWORK_KEY  5U
#define PAN_BROADCAST    0xFFFFU

// The value of the TLV of @p type, and its length, or NULL.
static uint8_t *tlv_find(otOperationalDatasetTlvs *ds, uint8_t type, uint8_t *len)
{
  uint16_t at = 0;
  while (at + 2U <= ds->mLength) {
    uint8_t t = ds->mTlvs[at];
    uint8_t l = ds->mTlvs[at + 1U];
    if (at + 2U + l > ds->mLength) {
      return NULL;
    }
    if (t == type) {
      *len = l;
      return &ds->mTlvs[at + 2U];
    }
    at = (uint16_t)(at + 2U + l);
  }
  return NULL;
}

static bool pan_is_broadcast(otOperationalDatasetTlvs *ds)
{
  uint8_t len;
  const uint8_t *pan = tlv_find(ds, TLV_PAN_ID, &len);
  return pan != NULL && len == 2U && ((uint16_t)(pan[0] << 8) | pan[1]) == PAN_BROADCAST;
}

static bool copy_read(otOperationalDatasetTlvs *ds)
{
  uint32_t type;
  size_t len;
  if (nvm3_getObjectInfo(nvm3_defaultHandle, NV_OLD_NET, &type, &len) != ECODE_NVM3_OK || len == 0 ||
      len > sizeof ds->mTlvs || nvm3_readData(nvm3_defaultHandle, NV_OLD_NET, ds->mTlvs, len) != ECODE_NVM3_OK) {
    return false;
  }
  ds->mLength = (uint8_t)len;
  return true;
}

bool rejoin_net_leave(otInstance *ot)
{
  otOperationalDatasetTlvs ds;
  uint8_t len;
  uint8_t *pan = NULL;
  bool ok = otDatasetGetActiveTlvs(ot, &ds) == OT_ERROR_NONE && ds.mLength > 0 &&
            (pan = tlv_find(&ds, TLV_PAN_ID, &len)) != NULL && len == 2U &&
            tlv_find(&ds, TLV_NETWORK_KEY, &len) != NULL && !pan_is_broadcast(&ds);
  // 1. The copy, before anything changes.
  ok = ok && nvm3_writeData(nvm3_defaultHandle, NV_OLD_NET, ds.mTlvs, ds.mLength) == ECODE_NVM3_OK;
  // 2. The same dataset on the broadcast PAN: the key, and so the counters, as they were.
  if (ok) {
    pan[0] = (uint8_t)(PAN_BROADCAST >> 8);
    pan[1] = (uint8_t)PAN_BROADCAST;
    ok = otDatasetSetActiveTlvs(ot, &ds) == OT_ERROR_NONE;
  }
  secure_zero(&ds, sizeof ds);   // the network key: no copy left on the stack
  return ok;
}

bool rejoin_net_put_back(otInstance *ot)
{
  otOperationalDatasetTlvs ds;
  bool ok = copy_read(&ds) && otDatasetSetActiveTlvs(ot, &ds) == OT_ERROR_NONE;
  secure_zero(&ds, sizeof ds);
  if (ok) {
    rejoin_net_drop();
  }
  return ok;
}

void rejoin_net_drop(void)
{
  (void)nvm3_deleteObject(nvm3_defaultHandle, NV_OLD_NET);
}

// Whether @p ds is the old network's dataset as an ask or a put back writes it:
// the copy's TLVs with only the values of the PAN ID and the two keys free.
// OpenThread's own write is not atomic (it destroys the stored network key and
// PSKc, imports the new ones, then saves the rest), so a reset inside one leaves
// the earlier dataset with either key unreadable (zeros); the keys are not
// compared for that reason, and a TLV either dataset lacks must be absent in
// both. A
// commissioner's dataset never matches: its write holds only the key, channel
// and PAN ID, and the leader's full one a new extended PAN ID and timestamp.
static bool is_ours(const otOperationalDatasetTlvs *ds, const otOperationalDatasetTlvs *copy)
{
  if (ds->mLength != copy->mLength) {
    return false;
  }
  otOperationalDatasetTlvs a = *ds;
  otOperationalDatasetTlvs b = *copy;
  static const uint8_t free_types[] = { TLV_PAN_ID, TLV_PSKC, TLV_NETWORK_KEY };
  uint8_t len_a;
  uint8_t len_b;
  for (unsigned i = 0; i < sizeof free_types; i++) {
    uint8_t *va = tlv_find(&a, free_types[i], &len_a);
    uint8_t *vb = tlv_find(&b, free_types[i], &len_b);
    if ((va == NULL) != (vb == NULL) || (va != NULL && len_a != len_b)) {
      secure_zero(&a, sizeof a);
      secure_zero(&b, sizeof b);
      return false;
    }
    if (va != NULL) {
      memset(va, 0, len_a);
      memset(vb, 0, len_b);
    }
  }
  bool same = memcmp(a.mTlvs, b.mTlvs, a.mLength) == 0;
  secure_zero(&a, sizeof a);
  secure_zero(&b, sizeof b);
  return same;
}

rejoin_net_boot_t rejoin_net_boot(otInstance *ot)
{
  otOperationalDatasetTlvs copy;
  otOperationalDatasetTlvs now;
  uint32_t type;
  size_t len;
  if (nvm3_getObjectInfo(nvm3_defaultHandle, NV_OLD_NET, &type, &len) != ECODE_NVM3_OK) {
    return REJOIN_NET_NONE;
  }
  bool have_copy = copy_read(&copy);
  bool have_now = otDatasetGetActiveTlvs(ot, &now) == OT_ERROR_NONE && now.mLength > 0 && !pan_is_broadcast(&now);
  rejoin_net_boot_t what;
  if (have_now && have_copy && !is_ours(&now, &copy)) {
    what = REJOIN_NET_NEW;   // a commissioner's network, written at the admission
  } else if (have_now && have_copy &&
             now.mLength == copy.mLength && memcmp(now.mTlvs, copy.mTlvs, now.mLength) == 0) {
    what = REJOIN_NET_OLD;   // cut short after the copy, or after a put back's write
  } else if (have_copy) {
    // The broadcast PAN, no dataset, or the old one torn by a reset: the copy goes back.
    what = otDatasetSetActiveTlvs(ot, &copy) == OT_ERROR_NONE ? REJOIN_NET_OLD : REJOIN_NET_FAILED;
  } else {
    // No copy to read: the dataset as it is, unless it is no network at all.
    what = have_now ? REJOIN_NET_NONE : REJOIN_NET_FAILED;
  }
  secure_zero(&copy, sizeof copy);
  secure_zero(&now, sizeof now);
  if (what != REJOIN_NET_NEW) {
    rejoin_net_drop();
  }
  return what;
}
