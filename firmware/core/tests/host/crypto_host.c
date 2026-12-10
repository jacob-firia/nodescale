// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* crypto_port.h on the host, through OpenSSL 3's libcrypto. Tests only. */

#include "crypto_port.h"

#include <openssl/core_names.h>
#include <openssl/ec.h>
#include <openssl/evp.h>
#include <openssl/param_build.h>

static EVP_PKEY *public_key(const uint8_t xy[CRYPTO_P256_KEY_LEN])
{
  uint8_t point[1 + CRYPTO_P256_KEY_LEN] = {0x04};  // uncompressed: 04 || X || Y
  for (int i = 0; i < CRYPTO_P256_KEY_LEN; i++) {
    point[1 + i] = xy[i];
  }
  OSSL_PARAM_BLD *bld = OSSL_PARAM_BLD_new();
  OSSL_PARAM *params = NULL;
  EVP_PKEY_CTX *ctx = NULL;
  EVP_PKEY *key = NULL;
  if (bld == NULL || !OSSL_PARAM_BLD_push_utf8_string(bld, OSSL_PKEY_PARAM_GROUP_NAME, "prime256v1", 0) ||
      !OSSL_PARAM_BLD_push_octet_string(bld, OSSL_PKEY_PARAM_PUB_KEY, point, sizeof point) ||
      (params = OSSL_PARAM_BLD_to_param(bld)) == NULL ||
      (ctx = EVP_PKEY_CTX_new_from_name(NULL, "EC", NULL)) == NULL || EVP_PKEY_fromdata_init(ctx) <= 0 ||
      EVP_PKEY_fromdata(ctx, &key, EVP_PKEY_PUBLIC_KEY, params) <= 0) {
    key = NULL;
  }
  EVP_PKEY_CTX_free(ctx);
  OSSL_PARAM_free(params);
  OSSL_PARAM_BLD_free(bld);
  return key;
}

bool crypto_p256_verify(const uint8_t pubkey[CRYPTO_P256_KEY_LEN], const uint8_t digest[CRYPTO_DIGEST_LEN],
                        const uint8_t sig[CRYPTO_P256_SIG_LEN])
{
  bool ok = false;
  EVP_PKEY *key = public_key(pubkey);
  ECDSA_SIG *es = ECDSA_SIG_new();
  BIGNUM *r = BN_bin2bn(sig, 32, NULL);
  BIGNUM *s = BN_bin2bn(sig + 32, 32, NULL);
  unsigned char *der = NULL;
  EVP_PKEY_CTX *ctx = NULL;

  if (key == NULL || es == NULL || r == NULL || s == NULL || !ECDSA_SIG_set0(es, r, s)) {
    BN_free(r);
    BN_free(s);
    goto out;
  }
  r = s = NULL;  // es owns them now
  int der_len = i2d_ECDSA_SIG(es, &der);
  if (der_len <= 0 || (ctx = EVP_PKEY_CTX_new(key, NULL)) == NULL || EVP_PKEY_verify_init(ctx) <= 0) {
    goto out;
  }
  ok = EVP_PKEY_verify(ctx, der, (size_t)der_len, digest, CRYPTO_DIGEST_LEN) == 1;
out:
  EVP_PKEY_CTX_free(ctx);
  OPENSSL_free(der);
  ECDSA_SIG_free(es);
  EVP_PKEY_free(key);
  return ok;
}
