# SPDX-License-Identifier: Apache-2.0
# Copyright Firia, Inc. and NodeScale contributors
#
# sdk_pin(<sdk file> <sha256>): fail the configure unless <sdk file>, a path
# inside SISDK_DIR (wisun/plugin/sl_wisun_event_task.c), has this SHA-256.
#
# A few of our hooks into the SDK are written against one stock file's text: a
# header that takes the place of one stock function, or one that replaces a
# value where the stock file uses it. Each is right only for the file it was
# written against, so the project pins that file beside the hook. An SDK whose
# file differs stops the build until someone has checked the hook against the
# new file and moved the pin. Call it after sisdk_use_dir.
include_guard(GLOBAL)

function(sdk_pin file sha256)
    if(NOT DEFINED SISDK_DIR)
        message(FATAL_ERROR "sdk_pin: call sisdk_use_dir first")
    endif()
    set(_path "${SISDK_DIR}/${file}")
    if(NOT EXISTS "${_path}")
        message(FATAL_ERROR "sdk_pin: the SDK (${SISDK_DIR}) has no ${file}")
    endif()
    file(SHA256 "${_path}" _got)
    if(NOT _got STREQUAL "${sha256}")
        message(FATAL_ERROR "sdk_pin: ${file} has SHA-256 ${_got}, not the ${sha256} "
            "our hook was written against: check the hook against this file, then move the pin")
    endif()
endfunction()
