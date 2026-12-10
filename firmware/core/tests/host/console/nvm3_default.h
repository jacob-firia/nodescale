// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// NVM3 for test_console_busy: the calls sys_core.c's `nv` command and
// dm_core_init() make on the default instance, declared here and defined by
// the test.
#pragma once
#include <stddef.h>
#include <stdint.h>

typedef uint32_t Ecode_t;
typedef uint32_t nvm3_ObjectKey_t;
typedef struct nvm3_Handle {
  int unused;
} nvm3_Handle_t;

typedef struct {
  size_t availableMemory;
  int isMemoryLow;
  int isCacheLow;
  size_t additionalCacheNeeded;
} nvm3_MemInfo_t;

#define ECODE_NVM3_OK              0u
#define ECODE_NVM3_ERR_KEY_NOT_FOUND 0xF00Eu
#define NVM3_OBJECTTYPE_DATA       0u
#define NVM3_OBJECTTYPE_COUNTER    1u
#define NVM3_KEY_MAX               0xFFFFFu

extern nvm3_Handle_t *nvm3_defaultHandle;

Ecode_t nvm3_getObjectInfo(nvm3_Handle_t *h, nvm3_ObjectKey_t key, uint32_t *type, size_t *len);
Ecode_t nvm3_deleteObject(nvm3_Handle_t *h, nvm3_ObjectKey_t key);
size_t nvm3_enumObjects(nvm3_Handle_t *h, nvm3_ObjectKey_t *keys, size_t n, nvm3_ObjectKey_t min,
                        nvm3_ObjectKey_t max);
Ecode_t nvm3_getMemInfo(nvm3_Handle_t *h, nvm3_MemInfo_t *mem);
Ecode_t nvm3_getEraseCount(nvm3_Handle_t *h, uint32_t *count);
size_t nvm3_countObjects(nvm3_Handle_t *h);
size_t nvm3_countDeletedObjects(nvm3_Handle_t *h);
int nvm3_repackNeeded(nvm3_Handle_t *h);
Ecode_t nvm3_eraseAll(nvm3_Handle_t *h);
