// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The one thing the SDK's NVM3 takes from the device header on a host build
// (test_nv_reserve): the EFR32FG25's flash page, as the image's NVM3 has it.
#pragma once
#define FLASH_PAGE_SIZE 8192u
