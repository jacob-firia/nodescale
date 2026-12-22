# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# wp2_mg24_app: the WP2 board's MG24 coprocessor: OpenThread, BLE and the coprocessor link's
# server.
#
#   ./build.sh wp2_mg24_app          (from firmware/)
#
# The build runs `slc generate` first, which writes wp2_mg24_app.cmake (the
# slc target: the SDK's code and the sources the .slcp lists) and
# toolchain.cmake beside this file (firmware/tools/slc_generate.sh).
cmake_minimum_required(VERSION 3.25)
project(wp2_mg24_app VERSION 1.0 LANGUAGES C CXX ASM)
include(wp2_mg24_app.cmake)
# Every SDK path, generated or ours, goes through SISDK_DIR: the project's
# simplicity_sdk link, which the build makes (tools/slc_generate.sh).
include(${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/cmake/sisdk.cmake)
sisdk_use_dir(slc)
# ot_rtos/ keeps OpenThread's app and serial tasks off and sizes its stack task
# (its header says why); the SDK template config/'s copy comes from is pinned.
target_include_directories(slc BEFORE PUBLIC "${CMAKE_CURRENT_LIST_DIR}/../ot_rtos")
sdk_pin(openthread/config/sl_openthread_rtos_config.h
    caf6eaf5e5526c8fffb67d5b416f69c949d6f8635089b2a3dfea30c12683054d)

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

# main.c and app_init.c are listed in the .slcp, so the SLC-generated
# wp2_mg24_app.cmake compiles them into the slc target. The link server and
# its services, the NodeScale runtime and core's coprocessor link live outside the .slcp,
# so they are added here, and their headers go on the slc target's include
# path for app_init.c.
target_include_directories(slc PUBLIC
    ${CMAKE_CURRENT_LIST_DIR}/..
    ${CMAKE_CURRENT_LIST_DIR}/../board
    ${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/runtime
    ${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/core
    ${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/core/coproc_link
    ${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/core/uart_rpc
    ${CMAKE_CURRENT_LIST_DIR}/../../../../firmware/core/cbor/inc
)

# The coprocessor link carries whole IPv6 datagrams: every file takes uart_rpc's sizes
# from core/coproc_link/coproc_link_sizes.h, as on the other chip.
target_compile_definitions(slc PUBLIC
    UART_RPC_SIZES="coproc_link_sizes.h"
)

# The coprocessor link transmits by DMA (runtime/efr32/uart_hal.c): AppMain runs above
# OpenThread's stack task, and a polled write held it off for a whole frame.
# The instance's config header has no such option; its init reads this. The
# header UART (svc_port.c) too, for the same reason.
target_compile_definitions(slc PUBLIC
    SL_IOSTREAM_USART_FG_UART_ASYNC_TX=1
    SL_IOSTREAM_EUSART_HDR_UART_ASYNC_TX=1
)

# OpenThread's message pool, in 128-byte buffers (its default 44, the border
# router's 256). A router keeps an MPL copy of each multicast fragment
# beside the one it forwards and the one it reassembles, about 10 buffers
# each for a 1144-byte fragment; at 2 fragments a second 44 fill and the
# routers drop three quarters of their forwards. It is static RAM in OpenThread's instance, so the heap, which the
# SDK sizes from what RAM is left, is 32 KB smaller for it. On slc, so
# OpenThread's core sees it.
target_compile_definitions(slc PUBLIC
    OPENTHREAD_CONFIG_NUM_MESSAGE_BUFFERS=256
)

# Children a router takes (the SDK's 10). Thread keeps a partition's routers
# between 16 and 23 (OpenThread's upgrade and downgrade thresholds), and every
# other node is a router's child. Ten a router capped a mesh near 230 nodes,
# fewer where they bunch round a few routers; a node that finds every router in
# range full stays detached. 32 holds a field site of a few hundred nodes.
target_compile_definitions(slc PUBLIC
    OPENTHREAD_CONFIG_MLE_MAX_CHILDREN=32
)

# Thread's transmit power at boot, dBm (OpenThread's default is 0), until the
# main SoC sends node.txPwrCoproc, whose default is the same, at the start of
# each link session. The WP2's MG24 is the 10 dBm part (EFR32MG24A010), and
# RAIL holds a request to what the PA can do. The border router's ot-daemon
# asks for the same (OT_TX_POWER in deploy/openthread/entrypoint.sh), so both
# ends of a link transmit alike.
target_compile_definitions(slc PUBLIC
    OPENTHREAD_CONFIG_DEFAULT_TRANSMIT_POWER=10
)

# `ot macfilter`: for tests, shape a mesh deeper than its radios are
# apart (a node that filters out the border router reaches it through
# another router). Volatile: a reset clears it.
target_compile_definitions(slc PUBLIC
    OPENTHREAD_CONFIG_MAC_FILTER_ENABLE=1
)

# OpenThread's CLI is fed by the coprocessor link's ot_cli (svc_net.c defines
# sl_ot_cli_init), never a UART: the SDK's UART front end and its iostream
# platform UART, which wants a VCOM this board does not have, stay out of the
# build. A regenerate lists them again; this keeps them out.
set_source_files_properties(
    ${SISDK_DIR}/openthread_stack/util/third_party/openthread/examples/apps/cli/cli_uart.cpp
    ${SISDK_DIR}/openthread/platform-abstraction/efr32/iostream_uart.c
    PROPERTIES HEADER_FILE_ONLY TRUE
)

add_executable(wp2_mg24_app
    # The link server and its services
    ../antenna.c
    ../link_server.c
    ../ot_aes_radio.c
    ../svc_ble.c
    ../svc_net.c
    ../rejoin_net.c
    ../svc_port.c
    # The NodeScale runtime
    ../../../../firmware/runtime/app.c
    ../../../../firmware/runtime/app_rtos.c
    ../../../../firmware/runtime/led_mgr.c
    ../../../../firmware/runtime/reset.c
    ../../../../firmware/runtime/efr32/uart_hal.c
    # The coprocessor link (core/coproc_link), its RPC (core/uart_rpc) and the QCBOR it frames
    ../../../../firmware/core/coproc_link/coproc_link.c
    ../../../../firmware/core/uart_rpc/cobs.c
    ../../../../firmware/core/uart_rpc/crc16.c
    ../../../../firmware/core/uart_rpc/uart_receiver.c
    ../../../../firmware/core/uart_rpc/uart_rpc.c
    ../../../../firmware/core/uart_rpc/uart_sender.c
    ../../../../firmware/core/cbor/src/UsefulBuf.c
    ../../../../firmware/core/cbor/src/ieee754.c
    ../../../../firmware/core/cbor/src/qcbor_decode.c
    ../../../../firmware/core/cbor/src/qcbor_encode.c
    # SDK sources the runtime needs that the .slcp does not pull in
    ${SISDK_DIR}/platform_core/platform/emlib/src/em_wdog.c
    ${SISDK_DIR}/platform_core/platform/peripheral/src/sl_hal_emu.c
)

target_link_options(wp2_mg24_app PUBLIC
    # ot_aes_radio.c runs OpenThread's AES blocks on RADIOAES and drops its
    # key copies with the keys
    -Wl,--wrap=otPlatCryptoAesEncrypt
    -Wl,--wrap=otPlatCryptoDestroyKey
)

# Link with slc and write the image's .s37, .hex and .bin (cmake/slc_image.cmake).
slc_image(wp2_mg24_app)

# The join by name's default Thread key: the product's, when it names one
# (cmake/thread_key.cmake).
thread_key_apply(wp2_mg24_app)
