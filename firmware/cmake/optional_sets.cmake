# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# optional_sets.cmake: the optional feature sets an image compiles.
#
# An image's data model is the sets its CMakeLists names as required and the
# optional sets it compiles beside them: a core set shared/features_core.py
# lists in OPTIONAL_SETS (tagctl, the BLE asset tags; thrdnet, a Thread node's
# place in the mesh) or a pack's set. A set the image leaves out is
# absent from its generated features.h, with no FEATURE_<SET>_ENABLED, so the
# node never reports it and the core code that fills it is compiled out
# (`#if defined(FEATURE_<SET>_ENABLED)`). The gateway treats a node without it
# as an ordinary node.
#
# The optional sets come from the CMake variable NODESCALE_OPTIONAL_SETS, or
# else from the environment variable of the same name, read at every
# configure: a comma-separated list, empty for none. With neither, the image
# compiles the default its CMakeLists gives. The generator refuses a name the
# data model does not have. Change the choice on a clean build folder
# (`./build.sh <project> --clean`): a configure does not run again when only
# the environment changes.
#
#   NODESCALE_OPTIONAL_SETS= ./build.sh dk_fg25_app --clean   (no optional set)

include_guard(GLOBAL)

# Set <out> to the image's --sets argument: <required> (a comma-separated
# list) followed by the optional sets chosen, <default_optional> unless the
# variable says otherwise.
function(nodescale_image_sets out required default_optional)
    if(DEFINED NODESCALE_OPTIONAL_SETS)
        set(_optional "${NODESCALE_OPTIONAL_SETS}")
    elseif(DEFINED ENV{NODESCALE_OPTIONAL_SETS})
        set(_optional "$ENV{NODESCALE_OPTIONAL_SETS}")
    else()
        set(_optional "${default_optional}")
    endif()
    string(REPLACE " " "" _optional "${_optional}")
    if(_optional STREQUAL "")
        message(STATUS "Optional feature sets: none")
        set(${out} "${required}" PARENT_SCOPE)
    else()
        message(STATUS "Optional feature sets: ${_optional}")
        set(${out} "${required},${_optional}" PARENT_SCOPE)
    endif()
endfunction()
