// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A page's heading, drawn where the app shell wants it.
 *
 * An app whose shell has a header band at the top of each page mounts
 * `PageHeadingSlotProvider` with the band's element; every `PageHeading`
 * below it portals into the band. Without a slot the heading renders where
 * it stands, so a screen shared between apps reads the same in either.
 *
 * The shell may also give a `status` for the heading's far end (a connection
 * dot), drawn on every page that does not give its own.
 */

import { createContext, useContext, type ReactElement, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { ActionIcon, Group, Title } from '@mantine/core'
import { IconArrowLeft } from '@tabler/icons-react'
import { Link } from 'react-router-dom'

interface PageHeadingSlot {
  readonly slot: HTMLElement | null
  readonly status: ReactNode
}

const PageHeadingSlotContext = createContext<PageHeadingSlot>({
  slot: null,
  status: null,
})

export function PageHeadingSlotProvider({
  slot,
  status = null,
  children,
}: {
  readonly slot: HTMLElement | null
  /** Drawn at the far end of every heading that gives no `status` itself. */
  readonly status?: ReactNode
  readonly children: ReactNode
}): ReactElement {
  return (
    <PageHeadingSlotContext.Provider value={{ slot, status }}>
      {children}
    </PageHeadingSlotContext.Provider>
  )
}

export interface PageHeadingProps {
  readonly title: ReactNode
  /** The way back, drawn as an arrow before the title. */
  readonly back?: { readonly label: string; readonly to: string }
  /** Beside the title: a status badge, a freshness dot. */
  readonly adornment?: ReactNode
  /** At the far end: the page's own buttons. */
  readonly actions?: ReactNode
  /**
   * Last, at the far end: what this page is connected to (a device page's
   * contact dot). Leave it out for the shell's; `null` draws none.
   */
  readonly status?: ReactNode
  /**
   * The title shown whole: it wraps, and the adornment moves under it when the
   * line is full. Off (the default), a long title is cut with an ellipsis and
   * the adornment stays beside it. An app turns it on for titles a person
   * names, which a phone would otherwise cut.
   */
  readonly wrapTitle?: boolean
}

export function PageHeading({
  title,
  back,
  adornment,
  actions,
  status,
  wrapTitle = false,
}: PageHeadingProps): ReactElement {
  const { slot, status: shellStatus } = useContext(PageHeadingSlotContext)
  const end = status === undefined ? shellStatus : status
  const heading = (
    <Group justify="space-between" align="center" gap="sm" wrap="nowrap" w="100%">
      <Group
        gap={wrapTitle ? 'xs' : 'sm'}
        align="center"
        wrap={wrapTitle ? 'wrap' : 'nowrap'}
        miw={0}
        {...(wrapTitle ? { style: { flex: '1 1 0%' } } : {})}
      >
        {back && (
          <ActionIcon
            component={Link}
            to={back.to}
            variant="subtle"
            size="md"
            aria-label={back.label}
            title={back.label}
          >
            <IconArrowLeft size={20} />
          </ActionIcon>
        )}
        <Title
          order={2}
          style={
            wrapTitle
              ? { overflowWrap: 'anywhere' }
              : {
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }
          }
        >
          {title}
        </Title>
        {adornment}
      </Group>
      {end == null ? (
        actions
      ) : (
        <Group gap="sm" align="center" wrap="nowrap" style={{ flexShrink: 0 }}>
          {actions}
          {end}
        </Group>
      )}
    </Group>
  )
  return slot ? createPortal(heading, slot) : heading
}
