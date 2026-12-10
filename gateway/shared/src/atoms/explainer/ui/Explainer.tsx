// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useState } from 'react'
import {
  ActionIcon,
  Anchor,
  Divider,
  List,
  Popover,
  Stack,
  Text,
} from '@mantine/core'
import { IconInfoCircle } from '@tabler/icons-react'

/** Content shown inside an Explainer popover. */
export interface ExplainerContent {
  /** What is being explained, in the operator's words. */
  readonly title: string
  /** One or two plain sentences saying what this state or value means. */
  readonly body: string
  /**
   * The things that could have produced it. Present these as possibilities,
   * never as a diagnosis — an explainer exists because the UI could not tell
   * the operator which one it is.
   */
  readonly causes?: readonly string[]
  /** Optional deeper reference. */
  readonly learnMoreHref?: string
  readonly learnMoreLabel?: string
}

export interface ExplainerProps {
  readonly content: ExplainerContent
  /** Accessible name for the trigger. Defaults to "Explain: {title}". */
  readonly label?: string
  readonly size?: number
  readonly width?: number
}

/**
 * An info-icon trigger that opens a plain-language explanation of whatever it
 * sits beside.
 *
 * Every operator-visible state, value, or verdict should be explainable in
 * place. A status word carries no information about how much confidence to
 * place in it or what to do next, and someone reading a screen at a site
 * cannot go find out — so the explanation travels with the label.
 *
 * Click-triggered rather than hover: the content is meant to be read, and
 * hover popovers cannot be read on touch devices or held open while reading.
 */
export function Explainer({
  content,
  label,
  size = 14,
  width = 320,
}: ExplainerProps): React.ReactElement {
  const [opened, setOpened] = useState(false)
  const accessibleName = label ?? `Explain: ${content.title}`

  return (
    <Popover
      opened={opened}
      onChange={setOpened}
      width={width}
      position="top"
      withArrow
      shadow="md"
      trapFocus
      withinPortal
    >
      <Popover.Target>
        <ActionIcon
          variant="subtle"
          color="gray"
          size={size + 8}
          aria-label={accessibleName}
          aria-expanded={opened}
          onClick={() => setOpened(o => !o)}
        >
          <IconInfoCircle size={size} />
        </ActionIcon>
      </Popover.Target>

      <Popover.Dropdown>
        <Stack gap="xs">
          <Text size="sm" fw={600}>
            {content.title}
          </Text>
          <Text size="xs">{content.body}</Text>

          {content.causes !== undefined && content.causes.length > 0 && (
            <>
              <Divider size="xs" />
              <Text size="xs" c="dimmed">
                Any of these can cause it:
              </Text>
              <List size="xs" spacing={4}>
                {content.causes.map(cause => (
                  <List.Item key={cause}>{cause}</List.Item>
                ))}
              </List>
            </>
          )}

          {content.learnMoreHref !== undefined && (
            <Anchor
              size="xs"
              href={content.learnMoreHref}
              target="_blank"
              rel="noreferrer"
            >
              {content.learnMoreLabel ?? 'Learn more'}
            </Anchor>
          )}
        </Stack>
      </Popover.Dropdown>
    </Popover>
  )
}
