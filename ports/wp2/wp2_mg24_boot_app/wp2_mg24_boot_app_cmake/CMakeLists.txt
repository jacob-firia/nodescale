# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# wp2_mg24_boot_app: the WP2 MG24's application bootloader.
#
#   ./build.sh wp2_mg24_boot_app          (from firmware/)
#
# The build runs `slc generate` first, which writes wp2_mg24_boot_app.cmake (the
# slc target: the SDK's code and the sources the .slcp lists) and
# toolchain.cmake beside this file (firmware/tools/slc_generate.sh).
cmake_minimum_required(VERSION 3.25)
project(wp2_mg24_boot_app VERSION 1.0 LANGUAGES C CXX ASM)
include(wp2_mg24_boot_app.cmake)
# Every SDK path, generated or ours, goes through SISDK_DIR: the project's
# simplicity_sdk link, which the build makes (tools/slc_generate.sh).
include(${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/cmake/sisdk.cmake)
sisdk_use_dir(slc)
# app_base/ moves the application base (its headers say why); the SDK file it
# reads is pinned, since the move assumes how that file defines the address.
target_include_directories(slc BEFORE PUBLIC "${CMAKE_CURRENT_LIST_DIR}/../app_base")
sdk_pin(bootloader/platform/bootloader/api/btl_interface.h
    75f2405fe4fa66c28f0107b99a256401800b0f27adbd40258bb7c21079191bd9)

# Release configuration overrides
# Appended to slc target so flags appear AFTER SLC defaults (GCC last-flag-wins)
target_compile_options(slc PUBLIC
    $<$<AND:$<CONFIG:release>,$<COMPILE_LANGUAGE:C>>:-Os>
    $<$<AND:$<CONFIG:release>,$<COMPILE_LANGUAGE:C>>:-g0>
    $<$<AND:$<CONFIG:release>,$<COMPILE_LANGUAGE:C>>:-flto>
    $<$<AND:$<CONFIG:release>,$<COMPILE_LANGUAGE:CXX>>:-Os>
    $<$<AND:$<CONFIG:release>,$<COMPILE_LANGUAGE:CXX>>:-g0>
    $<$<AND:$<CONFIG:release>,$<COMPILE_LANGUAGE:CXX>>:-flto>
)
# Communication support: the define must be on the slc target so the SDK's
# btl_main.c sees it. btl_main.c includes the SDK's own
# communication/btl_communication.h; the project root is on the path for this
# project's headers.
target_include_directories(slc PUBLIC
    "${CMAKE_CURRENT_LIST_DIR}/.."
)
target_compile_definitions(slc PUBLIC
    $<$<CONFIG:release>:NDEBUG>
    BOOTLOADER_SUPPORT_COMMUNICATION=1
    # The WP2 MG24's crystal (wp2_mg24_app's sl_clock_manager_oscillator_config.h):
    # util_getClockFreq() reads it once boot_comm_rpc.c runs SYSCLK from the HFXO.
    BSP_CLK_HFXO_FREQ=40000000
)
target_link_options(slc INTERFACE
    $<$<CONFIG:release>:-flto>
    $<$<CONFIG:release>:-Wl,--strip-all>
)

add_executable(wp2_mg24_boot_app
    # Custom bootloader communication sources
    ../boot_comm_rpc.c
    ../uart_hal_btl.c
    # QCBOR library
    ../../../../firmware/core/cbor/src/UsefulBuf.c
    ../../../../firmware/core/cbor/src/ieee754.c
    ../../../../firmware/core/cbor/src/qcbor_decode.c
    ../../../../firmware/core/cbor/src/qcbor_encode.c
    ../../../../firmware/core/cbor/src/qcbor_err_to_str.c
    # The core's UART RPC (core/uart_rpc), over the bootloader's HAL
    # (uart_hal_btl.c, and uart_hal_ms in boot_comm_rpc.c)
    ../../../../firmware/core/uart_rpc/cobs.c
    ../../../../firmware/core/uart_rpc/crc16.c
    ../../../../firmware/core/uart_rpc/uart_receiver.c
    ../../../../firmware/core/uart_rpc/uart_rpc.c
    ../../../../firmware/core/uart_rpc/uart_sender.c
)

target_include_directories(wp2_mg24_boot_app PUBLIC
    ${CMAKE_CURRENT_LIST_DIR}/..
    ${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/core
    ${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/core/cbor/inc
)

target_compile_definitions(wp2_mg24_boot_app PUBLIC
    BOOTLOADER_SUPPORT_COMMUNICATION=1
    # A dfu_chunk of 1024 bytes (boot_comm_rpc.c), its CBOR and COBS; the
    # sender keeps uart_rpc's default.
    MAX_COBS_FRAME_SIZE=1100
)

# Link with slc and write the image's .s37, .hex and .bin (cmake/slc_image.cmake).
slc_image(wp2_mg24_boot_app)
