// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// OpenThread's operational dataset calls for the host tests, as the SDK's
// openthread/dataset.h declares them; the test defines them.
#pragma once
#include <stdint.h>

#include "openthread/instance.h"

#define OT_OPERATIONAL_DATASET_MAX_LENGTH 254

typedef struct otOperationalDatasetTlvs {
  uint8_t mTlvs[OT_OPERATIONAL_DATASET_MAX_LENGTH];
  uint8_t mLength;
} otOperationalDatasetTlvs;

otError otDatasetGetActiveTlvs(otInstance *aInstance, otOperationalDatasetTlvs *aDatasetTlvs);
otError otDatasetSetActiveTlvs(otInstance *aInstance, const otOperationalDatasetTlvs *aDatasetTlvs);
