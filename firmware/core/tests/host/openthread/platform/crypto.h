// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// OpenThread's platform key calls for the host tests, as the SDK's
// openthread/platform/crypto.h declares them; the test defines them.

#ifndef HOST_OPENTHREAD_PLATFORM_CRYPTO_H
#define HOST_OPENTHREAD_PLATFORM_CRYPTO_H

#include <stdbool.h>
#include <stdint.h>

#include "openthread/instance.h"

typedef uint32_t otCryptoKeyRef;

bool otPlatCryptoHasKey(otCryptoKeyRef aKeyRef);
otError otPlatCryptoDestroyKey(otCryptoKeyRef aKeyRef);

#endif
