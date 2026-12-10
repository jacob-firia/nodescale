// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The kit has no header UART: wp2_mg24_app's port service (svc_port.h)
// answers nothing, and the link server reports its requests as unknown.

#include "svc_port.h"

void svc_port_init(void)
{
}

bool svc_port_handle(const char *cmd, QCBORDecodeContext *args)
{
  (void)cmd;
  (void)args;
  return false;
}

void svc_port_reset_client(void)
{
}

void svc_port_poll(void)
{
}
