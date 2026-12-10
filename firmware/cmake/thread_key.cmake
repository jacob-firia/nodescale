# SPDX-License-Identifier: Apache-2.0
# Copyright Firia, Inc. and NodeScale contributors
#
# thread_key.cmake: the default Thread network key a node's join by name builds
# its dataset with (COPROC_LINK_THREAD_DEFAULT_KEY in core/coproc_link/coproc_link.h).
#
# The framework's default is its own published development key. A build that
# wants a different default names it in
# NODESCALE_THREAD_DEFAULT_KEY, as 32 hex digits: the CMake variable, or else
# the environment variable of the same name, read at every configure (export
# it in the build's environment, so every build.sh run
# gets it). The key is written to
# <build>/nodescale_thread_key/coproc_link_thread_key.h, which coproc_link.h includes in
# place of its default, so the key is in no source file of this repository and
# on no command line. tools/check_no_default_creds.py reads that header to
# refuse a secure image that carries that key. Unset, nothing is added
# and the header is removed.
#
# Usage, after the target is defined: thread_key_apply(<target>).

include_guard(GLOBAL)

function(thread_key_apply target)
    if(DEFINED NODESCALE_THREAD_DEFAULT_KEY)
        set(_key "${NODESCALE_THREAD_DEFAULT_KEY}")
    else()
        set(_key "$ENV{NODESCALE_THREAD_DEFAULT_KEY}")
    endif()
    set(_dir "${CMAKE_BINARY_DIR}/nodescale_thread_key")
    if(_key STREQUAL "")
        file(REMOVE "${_dir}/coproc_link_thread_key.h")
        return()
    endif()
    string(LENGTH "${_key}" _len)
    if(NOT _len EQUAL 32 OR NOT _key MATCHES "^[0-9a-fA-F]+$")
        message(FATAL_ERROR "NODESCALE_THREAD_DEFAULT_KEY is not 32 hex digits")
    endif()
    string(TOLOWER "${_key}" _key)
    string(REGEX REPLACE "([0-9a-f][0-9a-f])" "0x\\1, " _bytes "${_key}")
    string(REGEX REPLACE ", $" "" _bytes "${_bytes}")
    # file(CONFIGURE) rewrites the header only when its text changes, so a
    # reconfigure with the same key rebuilds nothing.
    file(CONFIGURE OUTPUT "${_dir}/coproc_link_thread_key.h" @ONLY CONTENT
"/* Written by cmake/thread_key.cmake from NODESCALE_THREAD_DEFAULT_KEY. */
#define COPROC_LINK_THREAD_DEFAULT_KEY \\
  { @_bytes@ }
")
    message(STATUS "NodeScale Thread default key: from NODESCALE_THREAD_DEFAULT_KEY")
    target_include_directories(${target} PRIVATE "${_dir}")
    target_compile_definitions(${target} PRIVATE COPROC_LINK_THREAD_KEY_FROM_BUILD)
endfunction()
