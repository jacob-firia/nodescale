// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The frame every Users dialog shares: centred at 440 px from a tablet's
 * width up; on a phone, the full width of the screen with square corners,
 * still centred vertically, so a role's three choices and an alert's two
 * lines keep the width they need.
 */
import type { ReactElement, ReactNode } from 'react'
import { Modal, useMatches } from '@mantine/core'

interface UsersDialogProps {
  readonly title: ReactNode
  readonly onClose: () => void
  readonly children: ReactNode
}

export function UsersDialog({ title, onClose, children }: UsersDialogProps): ReactElement {
  const phone = useMatches({ base: true, sm: false })
  return (
    <Modal
      opened
      onClose={onClose}
      title={title}
      closeButtonProps={{ 'aria-label': 'Close' }}
      centered
      size={phone ? '100%' : 'md'}
      xOffset={phone ? 0 : undefined}
      radius={phone ? 0 : undefined}
    >
      {children}
    </Modal>
  )
}
