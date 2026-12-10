// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The Micrium kernel's task list for test_console_busy: the types and calls
// sys_core.c's `os` command uses, declared here and defined by the test.
#pragma once
#include <stddef.h>

typedef unsigned int CPU_STK;
typedef unsigned int CPU_STK_SIZE;
typedef unsigned char OS_PRIO;

typedef struct os_tcb {
  const char *NamePtr;
  OS_PRIO Prio;
  CPU_STK_SIZE StkSize;
  struct os_tcb *DbgNextPtr;
} OS_TCB;

typedef struct {
  int Code;
} RTOS_ERR;

#define RTOS_ERR_NONE 0
#define DEF_NULL      NULL

extern OS_TCB *OSTaskDbgListPtr;
void OSTaskStkChk(OS_TCB *p_tcb, CPU_STK_SIZE *p_free, CPU_STK_SIZE *p_used, RTOS_ERR *p_err);
