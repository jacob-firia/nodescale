// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* crypto_port.h on the FG25, through PSA crypto. Compiled into secure builds only
 * (cmake/secure_profile.cmake, secure_profile_radio_check). */

#include "crypto_port.h"

#include <string.h>

#include "psa/crypto.h"

bool crypto_p256_verify(const uint8_t pubkey[CRYPTO_P256_KEY_LEN], const uint8_t digest[CRYPTO_DIGEST_LEN],
                        const uint8_t sig[CRYPTO_P256_SIG_LEN])
{
  uint8_t point[1 + CRYPTO_P256_KEY_LEN];
  point[0] = 0x04;  // uncompressed: 04 || X || Y
  memcpy(point + 1, pubkey, CRYPTO_P256_KEY_LEN);

  if (psa_crypto_init() != PSA_SUCCESS) {
    return false;
  }
  psa_key_attributes_t attr = PSA_KEY_ATTRIBUTES_INIT;
  psa_set_key_type(&attr, PSA_KEY_TYPE_ECC_PUBLIC_KEY(PSA_ECC_FAMILY_SECP_R1));
  psa_set_key_bits(&attr, 256);
  psa_set_key_usage_flags(&attr, PSA_KEY_USAGE_VERIFY_HASH);
  psa_set_key_algorithm(&attr, PSA_ALG_ECDSA(PSA_ALG_SHA_256));
  psa_key_id_t id = PSA_KEY_ID_NULL;
  if (psa_import_key(&attr, point, sizeof point, &id) != PSA_SUCCESS) {
    return false;
  }
  psa_status_t st = psa_verify_hash(id, PSA_ALG_ECDSA(PSA_ALG_SHA_256), digest, CRYPTO_DIGEST_LEN, sig,
                                    CRYPTO_P256_SIG_LEN);
  (void)psa_destroy_key(id);
  return st == PSA_SUCCESS;
}
