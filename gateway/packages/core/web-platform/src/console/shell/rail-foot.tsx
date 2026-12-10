// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useState, type ReactElement } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'

import { FreshnessDot } from '../../shared/ui/freshness-dot'
import { FreshnessProvider } from '../../shared/lib/freshness'
import { ChangePasswordItem } from '../../shared/ui/change-password-item'
import { RailDock, type RailDockProps } from '../../shared/ui/rail-dock'
import { logout, useCurrentUser } from '../session/session'
import { ChangePasswordDialog } from '../sign-in/change-password-dialog'
import { ColorSchemeMenu } from './color-scheme-menu'

/** The signed-in person, for the account button in the rail's dock. */
function useAccount(onChangePassword: () => void): RailDockProps['account'] {
  const user = useCurrentUser()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const onLogout = async (): Promise<void> => {
    try {
      await logout()
    } finally {
      queryClient.clear()
      navigate('/login')
    }
  }
  return {
    username: user.data?.username || 'User',
    displayName: user.data?.displayName ?? null,
    userRole: user.data?.role ?? null,
    onLogout: () => void onLogout(),
    items: <ChangePasswordItem onClick={onChangePassword} />,
  }
}

/**
 * The rail's foot: the signed-in person's account menu (with Change
 * password), the theme menu and the collapse control, in the dock.
 */
export function RailFoot({
  layout,
  onToggleCollapse,
}: {
  readonly layout: RailDockProps['layout']
  readonly onToggleCollapse: () => void
}): ReactElement {
  const [changing, setChanging] = useState(false)
  const account = useAccount(() => setChanging(true))
  return (
    <>
      <RailDock
        account={account}
        layout={layout}
        renderTheme={size => <ColorSchemeMenu size={size} />}
        onToggleCollapse={onToggleCollapse}
      />
      {changing && <ChangePasswordDialog onClose={() => setChanging(false)} />}
    </>
  )
}

/**
 * The gateway's connection, at the right of every page's heading: one dot per
 * mesh, graded on its last poll cycle, and the word "Live" while all are
 * green. A device page shows that device's contact instead.
 */
export const CONNECTION_STATUS = (
  <FreshnessProvider>
    <FreshnessDot label />
  </FreshnessProvider>
)
