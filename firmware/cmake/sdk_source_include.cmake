# SPDX-License-Identifier: Apache-2.0
# Copyright Firia, Inc. and NodeScale contributors
#
# sdk_source_include(<target> <sdk source> <header>): compile one SDK source of
# <target> with <header> included first (gcc's -include).
#
# Some SDK settings name something the SDK cannot know about: the USB serial
# number that is a string our code fills at boot, or a FreeRTOS trace hook that
# calls our code. The setting's value goes in the project's .slcp, so the generator
# writes it into the generated config header; the declaration it needs lives in a
# header of ours, given to the one SDK source that uses it. The generated
# config headers are then exactly what the generator writes, and no SDK file is edited.
#
# <sdk source> is the path inside the SDK (usb/protocol/usb/src/sl_usbd_core.c);
# it must name exactly one of <target>'s sources. Call it after sisdk_use_dir.
include_guard(GLOBAL)

function(sdk_source_include target source header)
    get_target_property(_srcs ${target} SOURCES)
    string(REPLACE "." "\\." _re "${source}")
    list(FILTER _srcs INCLUDE REGEX "/${_re}$")
    list(LENGTH _srcs _n)
    if(NOT _n EQUAL 1)
        message(FATAL_ERROR "sdk_source_include: ${source} names ${_n} sources of ${target}, not one")
    endif()
    get_filename_component(_header "${header}" ABSOLUTE)
    if(NOT EXISTS "${_header}")
        message(FATAL_ERROR "sdk_source_include: no header ${_header}")
    endif()
    set_property(SOURCE ${_srcs} TARGET_DIRECTORY ${target}
        APPEND PROPERTY COMPILE_OPTIONS "-include" "${_header}")
endfunction()
