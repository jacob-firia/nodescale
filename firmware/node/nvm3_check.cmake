# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# nv_stage.c reads NVM3's handle (unusedNvmSize, a field the SDK does not
# document) and counts on how nvm3_repack() copies and erases, as checked
# against simplicity_sdk_2026.6.1. Another SDK, or these files changed, stops
# the build until someone re-checks room_for() against the new NVM3 and
# records the new hashes here. Included by each image that compiles
# nv_stage.c (wp2_fg25_app, dk_fg25_app), with COPIED_SDK_PATH set and
# NVM3_DIR naming that project's copy of the SDK's emdrv/nvm3.
#
# Checked at configure time, and again whenever either file changes; CI's
# one image build (dk_fg25_app) runs it too.
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${NVM3_DIR}/inc/nvm3_generic.h ${NVM3_DIR}/src/nvm3.c)
file(SHA256 ${NVM3_DIR}/inc/nvm3_generic.h _nvm3_generic_sha)
file(SHA256 ${NVM3_DIR}/src/nvm3.c _nvm3_c_sha)
if(NOT COPIED_SDK_PATH STREQUAL "simplicity_sdk_2026.6.1"
   OR NOT _nvm3_generic_sha STREQUAL "3af19f3237adf793794b67af1174970713b542760a66838fc384b1c35aee8bac"
   OR NOT _nvm3_c_sha STREQUAL "8264e2e2a7aae50874946f90660f1f9cb3c6c0c0e6a5280569908470ecc9d9a3")
  message(FATAL_ERROR "NVM3 is not the one nv_stage.c was checked against "
          "(simplicity_sdk_2026.6.1): re-check room_for()'s read of unusedNvmSize "
          "and its repack bounds (core/tests/test_nv_reserve.c), then update the "
          "hashes in firmware/node/nvm3_check.cmake")
endif()
