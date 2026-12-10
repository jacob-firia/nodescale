# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# sisdk.cmake: build a project the EFR32 port's toolchain generates against
# the SDK its simplicity_sdk_<version> link names.
#
# A project's generated <project>.cmake names every SDK file relative to the
# project, as "../${COPIED_SDK_PATH}/...", and the project's
# simplicity_sdk_<version> link, which the build makes beside it
# (tools/slc_generate.sh), points at the SDK it builds with. So the compiler is
# given the same paths whichever SDK that is (include directories keep their
# "../" spelling, which reaches __FILE__ in SDK headers), and choosing another
# SDK (build.sh's SISDK_DIR) moves the link, never a path.
#
# Usage, in a project's hand-written CMakeLists.txt:
#
#   include(<project>.cmake)
#   include(${CMAKE_CURRENT_LIST_DIR}/../../cmake/sisdk.cmake)   # path to here
#   sisdk_use_dir(slc)
#   ...
#   target_sources(<project> PRIVATE ${SISDK_DIR}/platform_core/...)
#
# No project edits an SDK file; where one needs the SDK to behave differently,
# a header of ours does it (sdk_source_include, sdk_pin).

include_guard(GLOBAL)

# The secure build switch (secure_profile.cmake) rides on the same call.
include(${CMAKE_CURRENT_LIST_DIR}/secure_profile.cmake)
include(${CMAKE_CURRENT_LIST_DIR}/sdk_source_include.cmake)
include(${CMAKE_CURRENT_LIST_DIR}/sdk_pin.cmake)
include(${CMAKE_CURRENT_LIST_DIR}/thread_key.cmake)
include(${CMAKE_CURRENT_LIST_DIR}/slc_image.cmake)

# sisdk_use_dir(<target>): set SISDK_DIR to the project's simplicity_sdk link
# (spelled through the link, not resolved, so the paths stay the same) and
# apply the secure build profile to <target> (secure_profile_apply), which a dev
# build leaves untouched.
function(sisdk_use_dir target)
    if(NOT DEFINED COPIED_SDK_PATH)
        message(FATAL_ERROR "sisdk_use_dir: include the generated <project>.cmake first")
    endif()
    secure_profile_apply(${target})
    get_filename_component(_sdk "${CMAKE_CURRENT_SOURCE_DIR}/../${COPIED_SDK_PATH}" ABSOLUTE)
    # An SDK root holds simplicity_sdk.slcs (tools/sdk_fetch.sh's test too); the
    # SDK slt installs has no platform/ folder at its root.
    if(NOT EXISTS "${_sdk}/simplicity_sdk.slcs")
        message(FATAL_ERROR "sisdk_use_dir: ${_sdk} is not an SDK; build with build.sh, which links it")
    endif()
    set(SISDK_DIR "${_sdk}" PARENT_SCOPE)
endfunction()

# sisdk_sources(<out-var> <target>): the sources of <target> that come from
# the SDK tree, whether named under SISDK_DIR or, as the generated file names
# them, "../${COPIED_SDK_PATH}/...".
function(sisdk_sources out target)
    get_target_property(_src ${target} SOURCES)
    set(_mine "")
    string(LENGTH "${SISDK_DIR}/" _len)
    foreach(_s IN LISTS _src)
        string(SUBSTRING "${_s}" 0 ${_len} _head)
        if(_head STREQUAL "${SISDK_DIR}/" OR _s MATCHES "^\\.\\./${COPIED_SDK_PATH}/")
            list(APPEND _mine "${_s}")
        endif()
    endforeach()
    set(${out} "${_mine}" PARENT_SCOPE)
endfunction()
