// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* ot_aes_radio: OpenThread's AES blocks on RADIOAES, for keys PSA lets out.
 *
 * OpenThread decrypts each received MAC frame in its core, one 16-byte
 * AES-ECB block at a time through otPlatCryptoAesEncrypt, which on this part
 * goes through PSA to the Secure Engine: 738 us a block with the wrapped keys
 * the SDK prefers on a Secure Vault High part, 528 us with a plaintext key,
 * against 23 us on RADIOAES. A frame is some 13 blocks,
 * so about 10 ms of CPU, and a router hears every MPL copy of every
 * multicast fragment: at 1 packet/s that holds OpenThread's stack mutex for
 * up to 1.5 s and at 2/s WDOG0 resets the chip. On
 * RADIOAES a frame costs 1.5 ms.
 *
 * RADIOAES is shared with the radio's own transmit security; the SDK's
 * driver takes its lock in a task and saves and restores the engine's state
 * when an interrupt preempts it (sli_radioaes_management.c).
 *
 * The SDK already exports the MAC keys to plaintext RAM for transmit
 * security (radio_security.cpp, sli_ot_radio_security_set_mac_key), so a key
 * that PSA will export is used here on RADIOAES; one it will not export stays
 * on the Secure Engine. A key's copy is dropped when OpenThread destroys it,
 * since PSA may hand its id out again.
 */

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include <openthread/error.h>
#include <openthread/platform/crypto.h>

#include "ot_aes_radio.h"
#include "sli_protocol_crypto.h"

#define KEYS  6

typedef struct {
  otCryptoKeyRef ref;       // 0: free
  bool usable;              // exported: RADIOAES; not: the Secure Engine
  uint8_t key[16];
} aes_key_t;

static aes_key_t s_keys[KEYS];
static bool s_enabled = true;
static uint32_t s_fast, s_slow;   // blocks run on RADIOAES, on the Secure Engine

static aes_key_t *find(otCryptoKeyRef ref)
{
  aes_key_t *free_slot = NULL;
  for (int i = 0; i < KEYS; i++) {
    if (s_keys[i].ref == ref) {
      return &s_keys[i];
    }
    if (s_keys[i].ref == 0 && free_slot == NULL) {
      free_slot = &s_keys[i];
    }
  }
  if (free_slot == NULL) {
    return NULL;            // full: this key stays on the Secure Engine
  }
  size_t len = 0;
  free_slot->ref = ref;
  free_slot->usable = otPlatCryptoExportKey(ref, free_slot->key, sizeof free_slot->key, &len) == OT_ERROR_NONE
                      && len == sizeof free_slot->key;
  return free_slot;
}

otError __real_otPlatCryptoAesEncrypt(otCryptoContext *aContext, const uint8_t *aInput, uint8_t *aOutput);
otError ot_aes_radio_encrypt(otCryptoContext *aContext, const uint8_t *aInput, uint8_t *aOutput)
{
  if (s_enabled && aContext != NULL && aContext->mContext != NULL && aInput != NULL && aOutput != NULL) {
    aes_key_t *k = find(*(otCryptoKeyRef *)aContext->mContext);
    if (k != NULL && k->usable && sli_aes_crypt_ecb_radio(true, k->key, 128, aInput, aOutput) == SL_STATUS_OK) {
      s_fast++;
      return OT_ERROR_NONE;
    }
  }
  s_slow++;
  return __real_otPlatCryptoAesEncrypt(aContext, aInput, aOutput);
}

// The image links with --wrap=otPlatCryptoAesEncrypt. Weak, so an image can
// supply its own wrap around ot_aes_radio_encrypt.
__attribute__((weak)) otError __wrap_otPlatCryptoAesEncrypt(otCryptoContext *aContext, const uint8_t *aInput,
                                                            uint8_t *aOutput)
{
  return ot_aes_radio_encrypt(aContext, aInput, aOutput);
}

otError __real_otPlatCryptoDestroyKey(otCryptoKeyRef aKeyRef);
otError __wrap_otPlatCryptoDestroyKey(otCryptoKeyRef aKeyRef)
{
  for (int i = 0; i < KEYS; i++) {
    if (s_keys[i].ref == aKeyRef) {
      memset(&s_keys[i], 0, sizeof s_keys[i]);
    }
  }
  return __real_otPlatCryptoDestroyKey(aKeyRef);
}

void ot_aes_radio_enable(bool on)
{
  s_enabled = on;
}

bool ot_aes_radio_enabled(void)
{
  return s_enabled;
}

void ot_aes_radio_counts(uint32_t *fast, uint32_t *slow, unsigned *keys_usable, unsigned *keys_not)
{
  *fast = s_fast;
  *slow = s_slow;
  *keys_usable = *keys_not = 0;
  for (int i = 0; i < KEYS; i++) {
    if (s_keys[i].ref != 0) {
      (*(s_keys[i].usable ? keys_usable : keys_not))++;
    }
  }
}

void ot_aes_radio_clear_counts(void)
{
  s_fast = s_slow = 0;
}
