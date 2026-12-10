# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# wp2_fg25_boot_rcp: the bootloader of the WP2 HAT's FG25 in the RCP role.
#
#   ./build.sh wp2_fg25_boot_rcp          (from firmware/)
#
# The build runs `slc generate` first, which writes wp2_fg25_boot_rcp.cmake (the
# slc target: the SDK's code and the sources the .slcp lists) and
# toolchain.cmake beside this file (firmware/tools/slc_generate.sh).
cmake_minimum_required(VERSION 3.25)
project(wp2_fg25_boot_rcp VERSION 1.0 LANGUAGES C CXX ASM)
include(wp2_fg25_boot_rcp.cmake)
# Every SDK path, generated or ours, goes through SISDK_DIR: the project's
# simplicity_sdk link, which the build makes (tools/slc_generate.sh).
include(${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/cmake/sisdk.cmake)
sisdk_use_dir(slc)
# The boot line is read as a plain input (boot/btl_gpio_input.h says why).
sdk_source_include(slc bootloader/platform/bootloader/gpio/gpio-activation/btl_gpio_activation_s2.c
    ${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/boot/btl_gpio_input.h)
sdk_pin(bootloader/platform/bootloader/gpio/gpio-activation/btl_gpio_activation_s2.c
    84ff4e82efbde28d1b4cd437a3a0148a885b2e4fff3f93b2e066c9934ce2b6ba)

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
target_compile_definitions(slc PUBLIC
    $<$<CONFIG:release>:NDEBUG>
)
target_link_options(slc INTERFACE
    $<$<CONFIG:release>:-flto>
    $<$<CONFIG:release>:-Wl,--strip-all>
)

add_executable(wp2_fg25_boot_rcp)

# Link with slc and write the image's .s37, .hex and .bin (cmake/slc_image.cmake).
slc_image(wp2_fg25_boot_rcp)
