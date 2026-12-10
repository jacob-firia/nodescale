# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# wp2_mg24_rcp_ot: OpenThread RCP for the WP2 HAT's MG24.
#
#   ./build.sh wp2_mg24_rcp_ot          (from firmware/)
#
# The build runs `slc generate` first, which writes wp2_mg24_rcp_ot.cmake (the
# slc target: the SDK's code and the sources the .slcp lists) and
# toolchain.cmake beside this file (firmware/tools/slc_generate.sh).
cmake_minimum_required(VERSION 3.25)
project(wp2_mg24_rcp_ot VERSION 1.0 LANGUAGES C CXX ASM)
# The slc target: the OpenThread RCP stack, the EFR32 platform and the
# Spinel UART, as generated from ../wp2_mg24_rcp_ot.slcp.
include(wp2_mg24_rcp_ot.cmake)
# Every SDK path, generated or ours, goes through SISDK_DIR: the project's
# simplicity_sdk link, which the build makes (tools/slc_generate.sh).
include(${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/cmake/sisdk.cmake)
sisdk_use_dir(slc)

# Release configuration overrides
# Appended to slc target so flags appear AFTER SLC defaults (GCC last-flag-wins)
target_compile_options(slc PUBLIC
    $<$<AND:$<CONFIG:release>,$<COMPILE_LANGUAGE:C>>:-g0>
    $<$<AND:$<CONFIG:release>,$<COMPILE_LANGUAGE:CXX>>:-g0>
)
target_compile_definitions(slc PUBLIC
    $<$<CONFIG:release>:NDEBUG>
)

add_executable(wp2_mg24_rcp_ot)

# Link with slc and write the image's .s37, .hex and .bin (cmake/slc_image.cmake).
slc_image(wp2_mg24_rcp_ot SIZE)

# `diag antenna` (app.c): the SDK's platform diagnostics have a fixed command
# table, so app.c wraps the diag command line and the output callback.
target_link_options(wp2_mg24_rcp_ot PRIVATE
    -Wl,--wrap=otDiagProcessCmdLine
    -Wl,--wrap=otPlatDiagSetOutputCallback
)
