// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * WizardMobileHeader - Compact single-row mobile header for wizard layouts
 *
 * Layout: [✕ Exit]  [eyebrow: FLOW · DEVICE / step name]  [≡ 2/6 ▸]
 *
 * The exit button triggers the parent's cancel handler (with confirm dialog).
 * The steps button toggles the right-side drawer with the step list. The
 * center lockup carries the current STEP NAME (what this screen asks of the
 * tech) under a caps eyebrow with the flow name and, once selected, the
 * device identity — and is itself a tap target for the steps drawer.
 */

import type React from 'react'
import {
  ActionIcon,
  Box,
  Button,
  Group,
  Text,
  Tooltip,
  UnstyledButton,
} from '@mantine/core'
import {
  IconChevronDown,
  IconChevronRight,
  IconListNumbers,
  IconX,
} from '@tabler/icons-react'
import { truncateMiddle } from '../../lib/truncate-middle'
import type { WizardDeviceIdentity } from './wizard.types'

const MONO_FONT = "'JetBrains Mono', monospace"

const LOCKUP_STYLE = {
  flex: 1,
  minWidth: 0,
  textAlign: 'center',
} as const

const EYEBROW_ROW_STYLE = {
  display: 'flex',
  justifyContent: 'center',
  gap: 4,
} as const

/* The flow name yields, the device segment never does — CSS end-ellipsis
   on the combined line would eat the middle-truncated name's tail, the
   exact suffix truncateMiddle exists to preserve. */
const EYEBROW_FLOW_STYLE = { minWidth: 0 } as const
const EYEBROW_DEVICE_STYLE = { flex: 'none' } as const

interface WizardMobileHeaderProps {
  /** Static wizard title (e.g. "Commission Device") */
  title: string
  /** Compact flow name for the eyebrow; falls back to title */
  shortTitle?: string | undefined
  /** Device the wizard operates on — shown in the eyebrow once selected */
  device?: WizardDeviceIdentity | undefined
  /** Name of the current step (the unique step label) */
  currentStepName: string
  currentStep: number
  totalSteps: number
  onToggleDrawer: () => void
  /** Tap handler for the center lockup — undefined renders it inert (e.g. drawer hidden) */
  onTitlePress?: (() => void) | undefined
  drawerOpened: boolean
  onExit: () => void
  buttonHeight?: number
}

export function WizardMobileHeader({
  title,
  shortTitle,
  device,
  currentStepName,
  currentStep,
  totalSteps,
  onToggleDrawer,
  onTitlePress,
  drawerOpened,
  onExit,
  buttonHeight = 44,
}: WizardMobileHeaderProps): React.ReactElement {
  const lockupContent = (
    <>
      <Box style={EYEBROW_ROW_STYLE}>
        <Text
          fz={10}
          tt="uppercase"
          c="dimmed"
          lts="0.14em"
          truncate
          style={EYEBROW_FLOW_STYLE}
        >
          {shortTitle ?? title}
        </Text>
        {device && (
          <Text
            fz={10}
            c="blue.5"
            ff={MONO_FONT}
            lts="0.04em"
            style={EYEBROW_DEVICE_STYLE}
          >
            · {truncateMiddle(device.name, 18)}
          </Text>
        )}
      </Box>
      <Text fw={600} fz={16} ff="heading" truncate>
        {currentStepName}
      </Text>
    </>
  )

  return (
    <Group justify="space-between" wrap="nowrap" px="sm" py="xs" gap="xs">
      {/* Left: Exit button — gray, not red: red is reserved for
          safety-critical state (ISA-101), and exiting is safe — the
          draft persists */}
      <Tooltip label="Exit wizard">
        <ActionIcon
          variant="subtle"
          color="gray"
          size="lg"
          h={buttonHeight}
          w={buttonHeight}
          onClick={onExit}
          aria-label="Exit wizard"
        >
          <IconX size={20} />
        </ActionIcon>
      </Tooltip>

      {/* Center: flow/device eyebrow over the current step name */}
      {onTitlePress ? (
        <UnstyledButton
          style={LOCKUP_STYLE}
          onClick={onTitlePress}
          aria-label={`Step ${currentStep} of ${totalSteps}: ${currentStepName} — view steps`}
        >
          {lockupContent}
        </UnstyledButton>
      ) : (
        <Box style={LOCKUP_STYLE}>{lockupContent}</Box>
      )}

      {/* Right: Steps drawer toggle */}
      <Tooltip label={drawerOpened ? 'Hide steps' : 'View steps'}>
        <Button
          onClick={onToggleDrawer}
          variant="filled"
          color="blue"
          size="md"
          h={buttonHeight}
          radius="sm"
          pl="md"
          pr="sm"
          leftSection={<IconListNumbers size={18} />}
          rightSection={
            drawerOpened ? (
              <IconChevronDown size={14} />
            ) : (
              <IconChevronRight size={14} />
            )
          }
          aria-label={drawerOpened ? 'Hide steps' : 'View steps'}
        >
          {currentStep}/{totalSteps}
        </Button>
      </Tooltip>
    </Group>
  )
}
