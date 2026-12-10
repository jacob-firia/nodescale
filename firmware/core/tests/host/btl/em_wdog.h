// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// em_wdog for the host tests: runtime/reset.h includes it for nothing a test
// calls.
#pragma once
typedef int WDOG_PeriodSel_TypeDef;
