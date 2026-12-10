// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// NVM3 configuration for the host tests, as the image's generated
// config/nvm3_default_config.h holds it: the nvm3_default component's cache
// size, which wp2_fg25_app.slcp leaves as it is, and the .slcp's own settings.
#pragma once
#define NVM3_DEFAULT_CACHE_SIZE 200
#define NVM3_DEFAULT_MAX_OBJECT_SIZE 254
#define NVM3_DEFAULT_REPACK_HEADROOM 1280
#define NVM3_DEFAULT_NVM_SIZE 40960
