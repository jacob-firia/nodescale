// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * WizardMobileDrawer - Shared mobile step drawer for all wizard layouts
 *
 * Renders a right-side drawer containing the WizardStepper and a
 * "Discard & Exit" button. Positioned below the AppShell header + mobile wizard header.
 */

import type React from 'react'
import { useCallback, useMemo } from 'react'
import { Button, Box, Drawer, Stack, Text } from '@mantine/core'
import { OnlineIndicator } from '../online-indicator'
import { WizardStepper } from './wizard-stepper'
import type { WizardDeviceIdentity, WizardStepDef } from './wizard.types'

const SIDEBAR_WIDTH = 280

const MONO_FONT = "'JetBrains Mono', monospace"

const SCROLLABLE_BOX_STYLE = { flex: 1, overflowY: 'auto' as const } as const

const FOOTER_BOX_STYLE = {
  borderTop: '1px solid var(--mantine-color-default-border)',
} as const

const IDENTITY_BOX_STYLE = {
  borderBottom: '1px solid var(--mantine-color-default-border)',
} as const

/* Full name wraps here — the drawer is where a 100-char name is legible
   in full, unlike the truncated header chip/eyebrow. */
const WRAP_ANYWHERE_STYLE = { overflowWrap: 'anywhere' } as const

interface WizardMobileDrawerProps {
  opened: boolean
  onClose: () => void
  /** Device the wizard operates on — renders the identity block above the stepper */
  device?: WizardDeviceIdentity | undefined
  steps: WizardStepDef[]
  currentStep: number
  onStepClick?: (step: number) => void
  onCancelRequest: () => void
  cancelLabel: string
  drawerOffset: number
}

export function WizardMobileDrawer({
  opened,
  onClose,
  device,
  steps,
  currentStep,
  onStepClick,
  onCancelRequest,
  cancelLabel,
  drawerOffset,
}: WizardMobileDrawerProps): React.ReactElement {
  const handleStepClick = useCallback(
    (step: number) => {
      if (onStepClick && step < currentStep) {
        onStepClick(step)
        onClose()
      }
    },
    [onStepClick, currentStep, onClose]
  )

  const drawerStyles = useMemo(
    () => ({
      inner: { top: drawerOffset },
      overlay: { top: drawerOffset },
      content: { maxHeight: `calc(100dvh - ${drawerOffset}px)` },
    }),
    [drawerOffset]
  )

  const handleCancelClick = useCallback(() => {
    onClose()
    onCancelRequest()
  }, [onClose, onCancelRequest])

  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position="right"
      size={SIDEBAR_WIDTH}
      padding={0}
      withCloseButton={false}
      aria-label="Wizard steps"
      styles={drawerStyles}
    >
      <Stack gap={0} h="100%">
        <Box p="md" style={SCROLLABLE_BOX_STYLE}>
          {device && (
            <Box pb="sm" mb="sm" style={IDENTITY_BOX_STYLE}>
              <Stack gap={4}>
                <Text
                  ff={MONO_FONT}
                  fz="sm"
                  fw={600}
                  style={WRAP_ANYWHERE_STYLE}
                >
                  {device.name}
                </Text>
                {device.mac && (
                  <Text ff={MONO_FONT} fz="xs" c="dimmed">
                    {device.mac}
                  </Text>
                )}
                {device.isOnline !== null && (
                  <Box>
                    <OnlineIndicator online={device.isOnline} />
                  </Box>
                )}
              </Stack>
            </Box>
          )}
          <WizardStepper
            steps={steps}
            currentStep={currentStep}
            onStepClick={handleStepClick}
          />
        </Box>
        <Box p="md" style={FOOTER_BOX_STYLE}>
          <Button
            onClick={handleCancelClick}
            variant="default"
            size="md"
            fullWidth
          >
            {cancelLabel}
          </Button>
        </Box>
      </Stack>
    </Drawer>
  )
}
