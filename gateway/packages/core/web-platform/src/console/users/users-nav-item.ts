// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Users page's rail entry and the operation that opens the page. Kept
 * apart from the page so the rail can ask about it without loading the page,
 * which loads only when an owner opens it.
 */
import { IconUsers } from '@tabler/icons-react'

import type { ConsoleNavItem } from '../console-config'

export const USERS_OPERATION = 'GET /api/v1/users'

/** The rail entry to the Users page, shown only to a role that may open it. */
export const usersNavItem: ConsoleNavItem = {
  to: '/users',
  label: 'Users',
  icon: IconUsers,
  operation: USERS_OPERATION,
}
