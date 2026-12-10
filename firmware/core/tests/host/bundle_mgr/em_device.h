// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// test_bundle_mgr: what bundle_mgr.c takes from the device header on the host: the flash page
// and EMU_RSTCAUSE's bits (the values do not matter, only that they differ).
#pragma once
#define FLASH_PAGE_SIZE 8192u
#define EMU_RSTCAUSE_POR      (1u << 0)
#define EMU_RSTCAUSE_DVDDBOD  (1u << 1)
#define EMU_RSTCAUSE_DVDDLEBOD (1u << 2)
#define EMU_RSTCAUSE_DECBOD   (1u << 3)
#define EMU_RSTCAUSE_AVDDBOD  (1u << 4)
#define EMU_RSTCAUSE_IOVDD0BOD (1u << 5)
#define EMU_RSTCAUSE_VREGIN   (1u << 6)
