// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// OpenThread's platform key calls for the host tests, as the SDK's
// openthread/platform/crypto.h declares them; the test defines them.

#ifndef HOST_OPENTHREAD_PLATFORM_CRYPTO_H
#define HOST_OPENTHREAD_PLATFORM_CRYPTO_H

#include <stdbool.h>
#include <stdint.h>

#include "openthread/instance.h"

#include <stddef.h>

typedef uint32_t otCryptoKeyRef;

typedef enum {
  OT_CRYPTO_KEY_TYPE_RAW = 0,
} otCryptoKeyType;

typedef enum {
  OT_CRYPTO_KEY_ALG_VENDOR = 0,
} otCryptoKeyAlgorithm;

typedef enum {
  OT_CRYPTO_KEY_USAGE_EXPORT = 1 << 0,
} otCryptoKeyUsage;

typedef enum {
  OT_CRYPTO_KEY_STORAGE_PERSISTENT = 1,
} otCryptoKeyStorage;

otError otPlatCryptoImportKey(otCryptoKeyRef *aKeyRef, otCryptoKeyType aKeyType, otCryptoKeyAlgorithm aKeyAlgorithm,
                              int aKeyUsage, otCryptoKeyStorage aKeyPersistence, const uint8_t *aKey, size_t aKeyLen);
bool otPlatCryptoHasKey(otCryptoKeyRef aKeyRef);

#endif
