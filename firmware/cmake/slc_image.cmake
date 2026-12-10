# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# slc_image(<target> [SIZE]): make <target>, a project's executable, into a
# firmware image. It links <target> against `slc`, the target the generated
# <project>.cmake defines (the SDK's code and the sources the .slcp lists),
# through gcc, not g++, so no C++ standard library is added even where that
# target compiles C++. After each link it writes the image beside the .out three
# ways, Motorola S-records (.s37, what Commander flashes), Intel hex and raw
# binary (.bin, what an update carries), with the objcopy flags the generated
# toolchain.cmake sets; SIZE also prints its section sizes. A project whose
# .slcp names a post-build profile (.slpb, a bootloader's) gets, last, the
# step the generated file sets in post_build_command, run from the project
# folder.
#
# Included by sisdk.cmake; call it once per project, after the generated file.
function(slc_image target)
    cmake_parse_arguments(PARSE_ARGV 1 _image "SIZE" "" "")
    target_link_libraries(${target} PRIVATE slc)
    set_target_properties(${target} PROPERTIES LINKER_LANGUAGE C)
    set(_elf "$<TARGET_FILE:${target}>")
    set(_stem "$<TARGET_FILE_DIR:${target}>/$<TARGET_FILE_BASE_NAME:${target}>")
    set(_size)
    if(_image_SIZE)
        set(_size COMMAND ${CMAKE_SIZE_UTIL} "${_elf}")
    endif()
    add_custom_command(TARGET ${target} POST_BUILD
        COMMAND ${CMAKE_OBJCOPY} ${OBJCOPY_SREC_CMD} "${_elf}" "${_stem}.s37"
        COMMAND ${CMAKE_OBJCOPY} ${OBJCOPY_IHEX_CMD} "${_elf}" "${_stem}.hex"
        COMMAND ${CMAKE_OBJCOPY} ${OBJCOPY_BIN_CMD} "${_elf}" "${_stem}.bin"
        ${_size})
    if(post_build_command)
        add_custom_command(TARGET ${target} POST_BUILD
            WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}/..
            COMMAND ${post_build_command})
    endif()
endfunction()
