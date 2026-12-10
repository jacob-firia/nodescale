// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// NVM3 for the host tests: the calls a module under test makes on the
// default instance, declared here and defined by the test.
#pragma once
#include <stddef.h>
#include <stdint.h>

typedef uint32_t Ecode_t;
typedef uint32_t nvm3_ObjectKey_t;
typedef struct nvm3_Handle {
  size_t unusedNvmSize;   // the SDK's fields nv_stage.c reads
  size_t validNvmPageCnt;
  struct {
    size_t pageSize;      // 0 here: no repack frees anything, so nv_stage.c weighs the unused room alone
  } halInfo;
} nvm3_Handle_t;

#define ECODE_NVM3_OK 0u
#define ECODE_NVM3_ERR_KEY_NOT_FOUND 0xF00Eu

extern nvm3_Handle_t *nvm3_defaultHandle;

Ecode_t nvm3_getObjectInfo(nvm3_Handle_t *h, nvm3_ObjectKey_t key, uint32_t *type, size_t *len);
Ecode_t nvm3_readData(nvm3_Handle_t *h, nvm3_ObjectKey_t key, void *value, size_t len);
Ecode_t nvm3_writeData(nvm3_Handle_t *h, nvm3_ObjectKey_t key, const void *value, size_t len);
Ecode_t nvm3_deleteObject(nvm3_Handle_t *h, nvm3_ObjectKey_t key);
size_t nvm3_enumObjects(nvm3_Handle_t *h, nvm3_ObjectKey_t *keys, size_t n, nvm3_ObjectKey_t min,
                        nvm3_ObjectKey_t max);

#define NVM3_OBJECTTYPE_DATA 0u
#define NVM3_KEY_MAX 0xFFFFFu

typedef struct {
  size_t availableMemory;   // unused room less the repack reserve and the largest object
  int isMemoryLow;
} nvm3_MemInfo_t;
Ecode_t nvm3_getMemInfo(nvm3_Handle_t *h, nvm3_MemInfo_t *mem);
int nvm3_repackNeeded(nvm3_Handle_t *h);
Ecode_t nvm3_repack(nvm3_Handle_t *h);
#define ECODE_NVM3_ERR_STORAGE_FULL 0x0018u
