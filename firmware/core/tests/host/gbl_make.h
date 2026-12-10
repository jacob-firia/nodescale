// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* Signed GBLs made in the host tests, through OpenSSL's libcrypto. Tests only. */

#ifndef GBL_MAKE_H
#define GBL_MAKE_H

#include <openssl/evp.h>
#include <stdint.h>

#include "crypto_port.h"

typedef struct {
  uint8_t *data;
  uint32_t size;
} gbl_blob_t;

/** A new P-256 key; exits on failure. */
EVP_PKEY *gbl_make_key(void);

/** @p key's public point as crypto_port.h takes it: X then Y. */
void gbl_make_key_xy(EVP_PKEY *key, uint8_t xy[CRYPTO_P256_KEY_LEN]);

/**
 * A GBL: header, an application tag, a program tag of @p prog bytes, the
 * signature by @p key (none, and the header's signed bit clear, when NULL),
 * the end tag with its CRC, then @p pad bytes of 0xFF. Free its data.
 */
gbl_blob_t gbl_make(uint32_t prog, EVP_PKEY *key, uint32_t pad);

/** Little-endian, as the GBL format writes words. */
void gbl_put32(uint8_t *p, uint32_t v);

#endif /* GBL_MAKE_H */
