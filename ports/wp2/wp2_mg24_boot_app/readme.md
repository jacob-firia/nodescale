<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# WP2 MG24 UART-RPC Bootloader

The MG24's serial bootloader for standalone mode on the WP2 board. USART0, the FG25 link, runs on
**TX PC06 / RX PC07** (set in `wp2_mg24_boot_app.slcp`); PA05/PA06 face the Pi header. Entry is
software-only: the FG25 has no reset or boot wire to the MG24.

It runs the link at the application's 921600 (version -102 and later): it starts the 40 MHz
crystal first (`clock_from_hfxo()` in `boot_comm_rpc.c`; the reset's HFRCO is too loose for that
rate), reads the UART without pause into a 2 KB receive ring, and takes `dfu_chunk`s of up to
1024 bytes. The FG25 (`firmware/node/coproc_dfu.c`) probes at that rate only and refuses a bootloader
older than -102, so an MG24 with an older one takes a new bootloader by an SWD flash.

## Signed images

The project carries the signature component (`bootloader_aes_sha_ecdsa`), and a dev build does
not enforce signed upgrades. The parser still verifies a GBL's signature tag whenever the GBL
carries one, against the key the chip holds: the Secure Engine's, or else the one in the top flash
page. An MG24 that holds no key (none in the Secure Engine, that page blank) therefore refuses
every signed GBL and takes only an unsigned one. It refuses at the chunk that carries the
signature tag, at the GBL's end, after the application has been overwritten, so the MG24 stays in
this bootloader until an image it takes is sent. A secure FG25 core sends only signed images
(`firmware/docs/FirmwareUpdate.md` 3.1), so it can never update such an MG24: that needs a dev
core on the FG25, or a secure bootloader holding the key, flashed by SWD.

This bootloader is based on the Silabs XMODEM bootloader project. It uses the UART-RPC protocol with CBOR encoding and COBS framing over UART. It implements the Gecko Bootloader Host Communication Interface: https://docs.silabs.com/mcu-bootloader/latest/gecko-bootloader-api/communication

## Entering the bootloader

The bootloader is org'd at 0x08000000, the base of Flash, so it always runs first on boot.
It uses the enterBootloader() function to decide whether to wait for UART comms (with a timeout) or immediately jump to application.

* That function will check the "reset reason", and if it's a software reset (EMU_RSTCAUSE_SYSREQ) it will look for a flag at the base of RAM that the application or bootloader itself can set prior to issuing a software reset.
  * The application can use bootloader_rebootAndInstall() to set the reset reason to BOOTLOADER_RESET_REASON_BOOTLOAD and enter the bootloader.
  * The bootloader (once it has finished its work) will use reset_resetWithReason(BOOTLOADER_RESET_REASON_GO) to set the reset reason accordingly, telling itself to jump straight to the app image when it resets.
* A hardware reset (Power on reset EMU_RSTCAUSE_POR, watchdog, etc) does not make the bootloader wait for UART commands; that is decided in the enterBootloader() function in btl_main.c.


## Memory Configuration

The bootloader is slightly larger than the 24k (0x6000) default BTL_APPLICATION_BASE, where the bootloader expects to jump to the application, and the configurator has no setting for that default.

* This project moves BTL_APPLICATION_BASE to 0x10000 (64k) without editing the SDK: `app_base/` sits ahead of the SDK on the include path and wraps the SDK's `api/btl_interface.h`, and `boot_comm_rpc.c` asserts the address.
*  It can be reduced to 32k (0x8000) by compiling with -Os and adjusting the constant; unoptimized code is easier to debug.


## Debugging
If there's a valid application at the application base address, the bootloader will jump to it after initialization. To prevent this during debugging, put a breakpoint in SystemInit2(), in `<SDK>/platform/bootloader/core/btl_main.c`

