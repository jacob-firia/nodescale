// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The bootloader's storage calls for the host tests (test_fw_slot).
#pragma once
#include <stddef.h>
#include <stdint.h>

#define BOOTLOADER_STORAGE_VERIFICATION_CONTEXT_SIZE 384

typedef struct {
  uint32_t address;
  uint32_t length;
} BootloaderStorageSlot_t;

int32_t bootloader_getStorageSlotInfo(uint32_t slotId, BootloaderStorageSlot_t *slot);
int32_t bootloader_readStorage(uint32_t slotId, uint32_t offset, uint8_t *buffer, size_t length);
int32_t bootloader_writeStorage(uint32_t slotId, uint32_t offset, uint8_t *buffer, size_t length);
int32_t bootloader_eraseRawStorage(uint32_t address, size_t length);
int32_t bootloader_initVerifyImage(uint32_t slotId, void *context, size_t contextSize);
int32_t bootloader_continueVerifyImage(void *context, void *metadataCallback);
int32_t bootloader_setImageToBootload(int32_t slotId);
