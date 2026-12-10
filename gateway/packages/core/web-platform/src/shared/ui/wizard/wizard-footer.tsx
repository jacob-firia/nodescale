// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * WizardFooter - Shared sticky footer for all wizard layouts
 *
 * Renders:
 * - Error alert (persistent, dismissible)
 * - Validation alert (yellow, when no error)
 * - Action buttons: Back + Next/Submit (responsive sizing)
 */

import type React from 'react'
import {
  Button,
  Group,
  Alert,
  Box,
  Container,
  Paper,
  Tooltip,
} from '@mantine/core'
import {
  IconInfoCircle,
  IconAlertCircle,
  IconChevronRight,
  IconCircleCheck,
} from '@tabler/icons-react'

const FLOATING_BOX_STYLE = {
  position: 'sticky' as const,
  bottom: 0,
  zIndex: 1,
} as const

const MOBILE_FOOTER_STYLE = {
  position: 'sticky' as const,
  bottom: 0,
  borderTop: '1px solid var(--mantine-color-default-border)',
  // viewport-fit=cover lets this sticky footer reach the physical screen bottom,
  // so its buttons would sit under the iOS home indicator (and the side notch in
  // landscape). Add the safe-area insets on top of the base sm/md gutters — they
  // resolve to 0 on devices without insets, so portrait/desktop spacing is
  // unchanged. Longhand padding here replaces the Box's px/py props.
  paddingTop: 'var(--mantine-spacing-sm)',
  paddingBottom:
    'calc(var(--mantine-spacing-sm) + env(safe-area-inset-bottom, 0px))',
  paddingLeft:
    'calc(var(--mantine-spacing-md) + env(safe-area-inset-left, 0px))',
  paddingRight:
    'calc(var(--mantine-spacing-md) + env(safe-area-inset-right, 0px))',
} as const

const FLEX_1_STYLE = { flex: 1 } as const

const DESKTOP_PAPER_STYLE = {
  position: 'fixed' as const,
  bottom: 'var(--mantine-spacing-md)',
  right: 'var(--mantine-spacing-md)',
  zIndex: 100,
} as const

interface WizardFooterProps {
  currentStep: number
  totalSteps: number
  canProceed: boolean
  onNext: () => void
  onBack: () => void
  isSubmitting?: boolean
  nextLabel?: string
  submitLabel?: string
  isMobile: boolean
  buttonSize: string
  buttonHeight?: number
  errorMessage?: string | null
  onDismissError?: () => void
  validationMessage?: string | null
  maxWidth?: number
  /** Hide the entire footer on mobile when can't proceed and on step 1 with no error */
  hideOnMobileWhenDisabled?: boolean
}

export function WizardFooter({
  currentStep,
  totalSteps,
  canProceed,
  onNext,
  onBack,
  isSubmitting = false,
  nextLabel = 'Next',
  submitLabel = 'Submit',
  isMobile,
  buttonSize,
  buttonHeight,
  errorMessage,
  onDismissError,
  validationMessage,
  maxWidth = 800,
  hideOnMobileWhenDisabled = false,
}: WizardFooterProps): React.ReactElement | null {
  const isLastStep = currentStep === totalSteps

  // Hide footer on mobile when disabled (WizardSidebarLayout behavior)
  if (
    hideOnMobileWhenDisabled &&
    isMobile &&
    !canProceed &&
    currentStep === 1 &&
    !errorMessage
  ) {
    return null
  }

  return (
    <>
      {/* Floating validation/error feedback above footer (mobile only for validation, always for errors) */}
      {(errorMessage || (isMobile && validationMessage && !errorMessage)) && (
        <Box px="md" pb="xs" style={FLOATING_BOX_STYLE}>
          <Container size={maxWidth} px={0}>
            {errorMessage ? (
              <Alert
                color="red"
                icon={<IconAlertCircle size={20} />}
                py="xs"
                withCloseButton={!!onDismissError}
                onClose={onDismissError}
              >
                {errorMessage}
              </Alert>
            ) : (
              <Alert color="yellow" icon={<IconInfoCircle size={20} />} py="xs">
                {validationMessage}
              </Alert>
            )}
          </Container>
        </Box>
      )}

      {/* Footer */}
      {isMobile ? (
        <Box
          component="footer"
          bg="var(--mantine-color-default)"
          style={MOBILE_FOOTER_STYLE}
        >
          <Group gap="xs" wrap="nowrap">
            {currentStep > 1 && (
              <Button
                variant="outline"
                size={buttonSize}
                h={buttonHeight}
                onClick={onBack}
              >
                Back
              </Button>
            )}
            {!isLastStep ? (
              <Button
                variant="filled"
                size={buttonSize}
                h={buttonHeight}
                style={FLEX_1_STYLE}
                onClick={onNext}
                disabled={!canProceed}
                rightSection={<IconChevronRight size={16} />}
              >
                {nextLabel}
              </Button>
            ) : (
              <Button
                variant="filled"
                color="green"
                size={buttonSize}
                h={buttonHeight}
                style={FLEX_1_STYLE}
                onClick={onNext}
                disabled={!canProceed || isSubmitting}
                loading={isSubmitting}
                leftSection={<IconCircleCheck size={18} />}
              >
                {isSubmitting ? 'Processing...' : submitLabel}
              </Button>
            )}
          </Group>
        </Box>
      ) : (
        <Paper
          withBorder
          bg="var(--mantine-color-default)"
          p="md"
          style={DESKTOP_PAPER_STYLE}
        >
          <Group gap="xs">
            {currentStep > 1 && (
              <Button variant="outline" size={buttonSize} onClick={onBack}>
                Back
              </Button>
            )}
            <Tooltip
              label={validationMessage}
              disabled={canProceed || !validationMessage}
              position="top"
              withArrow
            >
              <div>
                {!isLastStep ? (
                  <Button
                    variant="filled"
                    size={buttonSize}
                    miw={180}
                    onClick={onNext}
                    disabled={!canProceed}
                    rightSection={<IconChevronRight size={16} />}
                  >
                    {nextLabel}
                  </Button>
                ) : (
                  <Button
                    variant="filled"
                    color="green"
                    size={buttonSize}
                    miw={180}
                    onClick={onNext}
                    disabled={!canProceed || isSubmitting}
                    loading={isSubmitting}
                    leftSection={<IconCircleCheck size={18} />}
                  >
                    {isSubmitting ? 'Processing...' : submitLabel}
                  </Button>
                )}
              </div>
            </Tooltip>
          </Group>
        </Paper>
      )}
    </>
  )
}
