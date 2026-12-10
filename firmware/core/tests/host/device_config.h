// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The image configuration the generated features.c reads, for the host tests:
// the reference node's factory mask. An application's sets take no bit.
#pragma once
#define FW_MAIN_VERSION    0.2f
#define CFG_FEATURE_SETS (FEATURE_NODE_ENABLED | FEATURE_PWR_ENABLED)
