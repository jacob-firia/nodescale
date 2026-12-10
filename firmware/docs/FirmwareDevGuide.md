<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Firmware development guide

Building, flashing and talking to a node from the command line. A port's build turns the core
(`firmware/core/`), the node core (`firmware/node/`) and the port's own seams into images; a debug
probe writes them; the node's USB console carries its CLI and its MicroPython REPL. The seams a
port fills in, and the checklist for adding a board, are [`ports/README.md`](../../ports/README.md).
This guide is the workflow every port shares, then the commands of the reference implementation.

## What a port's build provides

- **A vendor SDK pinned to an exact version** and fetched at build time, never copied into the
  repository. The build fetches it itself when it is missing, without prompting, so a question it
  cannot answer fails the build instead of waiting.
- **One entry point.** `firmware/build.sh <project>` builds every image a port registers: an
  application image per chip, its bootloader, and any radio coprocessor image. A port registers
  its images in `build.sh`'s own registry or in a downstream build's overlay
  (`product-projects.sh` beside `build.sh`, or the file `FIRMWARE_PRODUCT_PROJECTS` names). The
  registry entry also names the part a project flashes to, and for an application updated over
  the air, the prefix, version macro and `device_config.h` its OTA image is named from. The
  prefix is the image target's id (`main` for the main SoC, `coproc` for the coprocessor), the
  one the port's `fw_targets[]` and the gateway use; the registry's functions are listed in
  [`ports/README.md`](../../ports/README.md), "How the folder is laid out".
- **A host toolchain the build resolves itself**, so no environment beyond the install is needed.

`firmware/build.sh --help` lists the projects and the flags:

| Flag | Effect |
|---|---|
| `--clean` | Remove the build directory first |
| `--flash` | Flash over the debug probe after building |
| `--release` | `-Os`, LTO, no debug symbols; an application updated over the air also writes its OTA image at the repo root, named from its registry entry |
| `--variant <name>` | A debug build of a non-default configure preset (e.g. `batdrain`) |
| `all` (as the project) | Every project, bootloaders first |

Artifacts land in `<project>/<project>_cmake/build/debug/` or `build/release/`. `build.sh` prints
per-section flash and RAM sizes, classified by load address, on every build; read those rather
than a toolchain's `size`, which folds NOLOAD sections into bss.

The core builds on the host too: `make -C firmware/core/tests` runs it against host
implementations of every seam, which proves the core, not a port.

## Host setup

`git config core.symlinks true` is required: each folder's `CLAUDE.md` is a symlink to its
`AGENTS.md`. On Windows, use WSL's `git`, not Windows' `git.exe`, which does not keep the
symlinks.

Every node that runs Python needs `make`, `gcc` and `libc6-dev` to build MicroPython's
`mpy-cross` for the host (`gcc` installed without recommends lacks the C library headers, and
`mpy-cross` then stops at `string.h: No such file or directory`), and `python3` for the build's
generate step and the checks it runs. A secure profile's bootloader settings are preprocessed with
`cc` (`tools/check_secure_profile.py`).

## The serial console

```bash
sudo apt install tio
ls /dev/ttyACM* /dev/ttyUSB*
tio /dev/ttyACM0          # exit with Ctrl-T Q
```

A node enumerates over USB as a CDC serial port carrying its CLI. The MicroPython REPL and
`mpremote` use the same port ([`AppGuide.md`](../python/docs/AppGuide.md), "The raw REPL and
`mpremote`").

## USB passthrough on WSL2

WSL2 sees no USB device until it is forwarded from Windows with
[usbipd-win](https://github.com/dorssel/usbipd-win) (or the GUI
[wsl-usb-gui](https://gitlab.com/alelec/wsl-usb-gui), which also installs it). From an
administrator PowerShell:

```powershell
usbipd list                              # find each device's BUSID: the debug probe, the node's console
usbipd attach --wsl --busid <BUSID>
usbipd detach --busid <BUSID>            # then attach again after a power cycle or replug
```

`lsusb` in WSL shows the forwarded devices. A probe needs its vendor's udev rules in
`/etc/udev/rules.d/` (then `sudo udevadm control --reload-rules`) for non-root access.

### On the reference implementation

The reference port is a node on Silicon Labs EFR32 series 2 parts (the WP2 board, an FG25 main SoC
and an MG24 coprocessor) and two dev-kit builds; [`ports/README.md`](../../ports/README.md),
"Ports in this tree", lists them.

**Toolchain.** `slt install` in `firmware/` installs what `firmware/pkg.slt` pins, each at an exact
version: the Simplicity SDK 2026.6.1, GCC 14.2.rel1, CMake, Ninja, Commander and SLC; `pkg.lock`
beside it pins the SDK's revision. `build.sh` runs that install itself when it finds no SDK
(`tools/sdk_fetch.sh`); `SISDK_DIR` names an SDK installed elsewhere. Before each project builds,
`build.sh` links the SDK into it and generates its SDK output with `slc generate`
(`tools/slc_generate.sh`); none of it is in the repository. Run `build.sh` under `bash -lc` so a
login shell puts `slt` on `PATH`: `build.sh` and each project's `toolchain.cmake` resolve every
tool with `slt where`. Why the GCC version is pinned, and how `build.sh` keeps a build directory
on it, is `firmware/CLAUDE.md`.

**Host packages.** Beyond the ones above, a fresh Debian or Ubuntu machine needs:

```bash
sudo apt-get install -y bzip2 unzip python3 make gcc libc6-dev \
    libgssapi-krb5-2 libdbus-1-3 libglib2.0-0 \
    libgl1 libegl1 libx11-xcb1 libfontconfig1 libfreetype6 \
    libxcb-glx0 libxkbcommon0 libxkbcommon-x11-0
```

`unzip` unpacks the slt installer and `bzip2` the Commander archive slt fetches (slt's error
without it, `bzip2: Cannot exec`, does not name the package). The rest are Commander's runtime
libraries: it links `libgssapi_krb5.so.2`, `libdbus-1.so.3` and GLib, and its bundled Qt needs the
graphics libraries. Without them Commander installs but does not start; `build.sh` then skips
`.gbl` generation and bootloader CRC insertion with a warning, and `--flash` fails.

**Building.**

```bash
bash -lc 'cd firmware && ./build.sh wp2_fg25_app'
bash -lc 'cd firmware && ./build.sh all'
```

The projects are the WP2 images (`wp2_fg25_app`, `wp2_mg24_app`, their bootloaders
`wp2_*_boot_app`, the RCPs `wp2_fg25_rcp_wisun` and `wp2_mg24_rcp_ot` and their bootloaders
`wp2_*_boot_rcp`) and the dev-kit builds `dk_fg25_app` and `dk_mg24_app`. A bootloader's flashable
image is its CRC version, `<project>/artifact/<project>-crc.s37`. A `--release` build of
`wp2_fg25_app` or `wp2_mg24_app` writes `main-v<M>_<m>.gbl` or `coproc-v<M>_<m>.gbl`, its version
read from the project's `device_config.h` (`build_gbl` in `firmware/build.sh`).

**Flashing with Commander.** `./build.sh <project> --flash` runs `commander flash --device <part>`.
By hand:

```bash
commander-cli flash ports/wp2/wp2_fg25_app/wp2_fg25_app_cmake/build/debug/wp2_fg25_app.s37 \
    --device EFR32FG25A221F1920IM56 --serialno <J-Link serial>
commander-cli verify <file>.s37 --device <part> --serialno <J-Link serial>
commander-cli device info --device <part> --serialno <J-Link serial>
commander-cli adapter probe              # the adapters attached, and their serial numbers
```

| Part | `--device` |
|---|---|
| FG25 (WP2, the Wi-SUN RCP) | `EFR32FG25A221F1920IM56` |
| MG24 (WP2, the Thread RCP) | `EFR32MG24A010F1024IM40` |
| FG25 dev kit | `EFR32FG25B222F1920IM56` |
| MG24 dev kit | `EFR32MG24B210F1536IM48` |

- A downstream build's boards take the part its registry names (`product_device_part`), which
  `build.sh --flash` passes.
- `--serialno` picks the adapter when more than one is attached. `build.sh --flash` passes none,
  so use it with one adapter attached.
- A board on a WSTK's debug-out header needs the adapter in OUT mode
  (`commander-cli adapter dbgmode OUT`); in any other mode Commander programs the WSTK's own MCU.
  In OUT mode Commander cannot detect the target, so `--device` is required. A dev kit's own radio
  board is the reverse: MCU mode. `build.sh --flash` checks the mode for each project and names
  the fix.

**USB.** The reference node's console enumerates as `544d:5750`, the J-Link probe as `1366:xxxx`. For
non-root access to the J-Link, install the udev rules Commander ships (`99-jlink.rules`, in its
install directory).
