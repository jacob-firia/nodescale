# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# wp2_fg25_rcp_wisun: Wi-SUN RCP for the WP2 HAT's FG25.
#
#   ./build.sh wp2_fg25_rcp_wisun          (from firmware/)
#
# The build runs `slc generate` first, which writes wp2_fg25_rcp_wisun.cmake (the
# slc target: the SDK's code and the sources the .slcp lists) and
# toolchain.cmake beside this file (firmware/tools/slc_generate.sh).
cmake_minimum_required(VERSION 3.25)
project(wp2_fg25_rcp_wisun VERSION 1.0 LANGUAGES C CXX ASM)
# The slc target: the Wi-SUN RCP, the EFR32 platform and the host UART, as
# generated from ../wp2_fg25_rcp_wisun.slcp.
include(wp2_fg25_rcp_wisun.cmake)
# Every SDK path, generated or ours, goes through SISDK_DIR: the project's
# simplicity_sdk link, which the build makes (tools/slc_generate.sh).
include(${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/cmake/sisdk.cmake)
sisdk_use_dir(slc)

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

add_executable(wp2_fg25_rcp_wisun)

# Link with slc and write the image's .s37, .hex and .bin (cmake/slc_image.cmake).
slc_image(wp2_fg25_rcp_wisun SIZE)

# Keep build paths out of assert() strings, so the image does not depend on
# where the repository is checked out; not -ffile-prefix-map, which would stop
# gdb finding the sources. GCC takes the last map that matches, so the most
# specific folder comes last.
get_filename_component(_repo_dir ${CMAKE_CURRENT_LIST_DIR}/../../../.. ABSOLUTE)
target_compile_options(slc PRIVATE "SHELL:-fmacro-prefix-map=${_repo_dir}/=")
target_compile_options(wp2_fg25_rcp_wisun PRIVATE "SHELL:-fmacro-prefix-map=${_repo_dir}/=")
