// SPDX-License-Identifier: Apache-2.0
// Copyright Firia, Inc. and NodeScale contributors
//
// The stack of the SDK's Wi-SUN event task (ws_evt): 2 KiB instead of the
// SDK's 1000 bytes. The project gives this header to the SDK's
// wisun/plugin/sl_wisun_event_task.c alone, included first
// (sdk_source_include in its CMakeLists.txt).
//
// The SDK's Wi-SUN event manager runs its own event handlers in this task, and
// they print (sl_wisun_app_core.c): one join-state line takes the stock stack
// to 96 %. Ours (ports/wisun/node/net_wisun.c) only post to AppMain.
//
// The stock file defines the size itself and offers no setting. Its task
// attributes read ".stack_size = <the stock size>, .priority = <priority>", and
// this header makes them ".stack_size = <ours>, .priority = <the stock size>,
// .priority = <priority>": the later initializer of a member wins (C11 6.7.9),
// so the task gets our size and its own priority. The stock file's headers are
// read first, in its order, so the macro exists only for its body, where
// stack_size appears once, followed by .priority. That depends on the stock
// file's text, so the project pins its SHA-256 beside this hook (sdk_pin).
#ifndef WS_EVT_STACK_H
#define WS_EVT_STACK_H

#include "sl_common.h"
#include "sl_wisun_event_task.h"
#include "sl_wisun_api.h"
#include "sl_event_system.h"
#include "sl_status.h"
#include "sl_assert.h"
#include "cmsis_os2.h"

#define WS_EVT_STACK_BYTES 2048u
_Static_assert(WS_EVT_STACK_BYTES % 8u == 0u, "the RTOS takes the stack in 8-byte units");

// The overridden .priority is the point, so gcc is not to warn about it.
#pragma GCC diagnostic ignored "-Woverride-init"
#define stack_size stack_size = WS_EVT_STACK_BYTES, .priority

#endif
