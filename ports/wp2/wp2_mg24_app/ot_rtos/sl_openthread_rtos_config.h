// SPDX-License-Identifier: Apache-2.0
// Copyright Firia, Inc. and NodeScale contributors
//
// The MG24 images run only OpenThread's stack task, with 6144 bytes of stack.
// The link server runs in the runtime's AppMain task, and the CLI is fed by
// the coprocessor link (ot_cli), not a UART, so OpenThread's own app and serial tasks
// stay off. The sl_openthread_rtos_config.h that slc writes into config/ turns
// both tasks on for every image that is not a radio co-processor, and offers
// no setting for either. It also gives a Series 2 chip a 4608-byte stack task.
// So each MG24 project puts this folder ahead of config/ on its include path
// (CMakeLists.txt). This header reads the generated one, then sets the three
// values. The SDK template that slc writes it from is pinned beside the
// include path, since the values replace what that template defines.
#include_next "sl_openthread_rtos_config.h"

#undef SL_OPENTHREAD_ENABLE_APP_TASK
#define SL_OPENTHREAD_ENABLE_APP_TASK (0)
#undef SL_OPENTHREAD_ENABLE_SERIAL_TASK
#define SL_OPENTHREAD_ENABLE_SERIAL_TASK (0)
#undef SL_OPENTHREAD_STACK_TASK_MEM_SIZE
#define SL_OPENTHREAD_STACK_TASK_MEM_SIZE (6144)
