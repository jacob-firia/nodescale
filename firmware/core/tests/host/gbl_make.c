// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* Signed GBLs made in the host tests (gbl_make.h). */

#include "gbl_make.h"

#include <openssl/core_names.h>
#include <openssl/ec.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "ota/crc32.h"
#include "ota/sha256.h"

static void die(const char *what)
{
  printf("gbl_make: %s\n", what);
  exit(1);
}

void gbl_put32(uint8_t *p, uint32_t v)
{
  p[0] = (uint8_t)v;
  p[1] = (uint8_t)(v >> 8);
  p[2] = (uint8_t)(v >> 16);
  p[3] = (uint8_t)(v >> 24);
}

EVP_PKEY *gbl_make_key(void)
{
  EVP_PKEY *k = EVP_EC_gen("P-256");
  if (k == NULL) {
    die("cannot make a P-256 key");
  }
  return k;
}

void gbl_make_key_xy(EVP_PKEY *key, uint8_t xy[CRYPTO_P256_KEY_LEN])
{
  uint8_t point[1 + CRYPTO_P256_KEY_LEN];
  size_t len = 0;
  if (!EVP_PKEY_get_octet_string_param(key, OSSL_PKEY_PARAM_PUB_KEY, point, sizeof point, &len) ||
      len != sizeof point || point[0] != 0x04) {
    die("not an uncompressed P-256 public key");
  }
  memcpy(xy, point + 1, CRYPTO_P256_KEY_LEN);
}

static void sign_digest(EVP_PKEY *key, const uint8_t digest[32], uint8_t rs[64])
{
  EVP_PKEY_CTX *ctx = EVP_PKEY_CTX_new(key, NULL);
  unsigned char der[80];
  size_t der_len = sizeof der;
  if (ctx == NULL || EVP_PKEY_sign_init(ctx) <= 0 || EVP_PKEY_sign(ctx, der, &der_len, digest, 32) <= 0) {
    die("signing failed");
  }
  EVP_PKEY_CTX_free(ctx);
  const unsigned char *p = der;
  ECDSA_SIG *es = d2i_ECDSA_SIG(NULL, &p, (long)der_len);
  if (es == NULL || BN_bn2binpad(ECDSA_SIG_get0_r(es), rs, 32) != 32 ||
      BN_bn2binpad(ECDSA_SIG_get0_s(es), rs + 32, 32) != 32) {
    die("a signature that does not split into r and s");
  }
  ECDSA_SIG_free(es);
}

gbl_blob_t gbl_make(uint32_t prog, EVP_PKEY *key, uint32_t pad)
{
  uint32_t size = 16 + (8 + 28) + (8 + 4 + prog) + (key ? 72 : 0) + 12 + pad;
  gbl_blob_t b = {calloc(1, size), size};
  uint8_t *p = b.data;
  gbl_put32(p, 0x03A617EB), gbl_put32(p + 4, 8), gbl_put32(p + 8, 0x03000000), gbl_put32(p + 12, key ? 0x100 : 0);
  p += 16;
  gbl_put32(p, 0xF40A0AF4), gbl_put32(p + 4, 28);
  p += 8 + 28;
  gbl_put32(p, 0xFE0101FE), gbl_put32(p + 4, 4 + prog), gbl_put32(p + 8, 0x08006000);
  p += 12;
  for (uint32_t i = 0; i < prog; i++) {
    *p++ = (uint8_t)(i * 31u + (i >> 8));
  }
  if (key != NULL) {
    sha256_ctx_t c;
    uint8_t digest[32];
    sha256_init(&c);
    sha256_update(&c, b.data, (size_t)(p - b.data));
    sha256_final(&c, digest);
    gbl_put32(p, 0xF70A0AF7), gbl_put32(p + 4, 64);
    sign_digest(key, digest, p + 8);
    p += 72;
  }
  gbl_put32(p, 0xFC0404FC), gbl_put32(p + 4, 4);
  gbl_put32(p + 8, crc32_update(0, b.data, (size_t)(p + 8 - b.data)));
  p += 12;
  memset(p, 0xFF, pad);
  return b;
}
