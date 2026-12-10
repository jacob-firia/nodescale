<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Internal Storage Bootloader (Single Image with LZMA Compression)

This bootloader configuration for the **EFR32FG25** (1920 kB flash) on the WP2 board is the application bootloader for standalone mode. It touches no GPIO and no peripheral, so nothing about the WP2 pinout reaches it (`ports/wp2/WP2Hardware.md` §7).

## Configuration Overview

The bootloader uses internal main flash to store firmware update images with LZMA compression enabled to maximize the available update image size. The configuration supports a single storage slot.

### Storage Slot Configuration

**Slot 0** (`SLOT0_START`, `SLOT0_SIZE` in `wp2_fg25_boot_app.slcp`):
- **Storage Offset:** `0x08136000`
- **Storage Size:** 655,360 bytes (640 kB, 80 pages of 8 kB)

The slot holds compressed images of the `wp2_fg25_app` core and the MG24's images, and at its top the installed application.

### Memory Layout

The FG25's flash layout (layout 2; `firmware/docs/TheoryOfOps.md` 6.1 is the reference):

```
0x0800 0000  Bootloader (24 kB)
0x0800 6000  Core application (872 kB)
0x080E 0000  LittleFS (344 kB)
0x0813 6000  Slot 0 - Bootloader storage (640 kB)
0x081D 6000  NVM3 (40 kB)
0x081E 0000  End of flash (1920 kB total)
```
