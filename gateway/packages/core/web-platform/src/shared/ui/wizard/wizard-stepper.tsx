// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * WizardStepper - Vertical sidebar stepper for wizard navigation
 */

import type React from 'react'
import { useCallback, useMemo } from 'react'
import { NavLink, Stack, Box } from '@mantine/core'
import { IconCheck } from '@tabler/icons-react'
import type { WizardStepDef } from './wizard.types'

const COMPLETED_BUBBLE_STYLE = {
  width: 24,
  height: 24,
  borderRadius: '50%',
  backgroundColor: 'var(--mantine-color-green-6)',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
} as const

const CHECK_ICON_STYLE = { color: 'var(--mantine-color-white)' } as const

const NAV_LINK_DESCRIPTION_STYLE = { fontSize: 12 } as const

interface WizardStepItemProps {
  readonly stepDef: WizardStepDef
  readonly currentStep: number
  readonly onStepClick?: (step: number) => void
}

function WizardStepItem({
  stepDef,
  currentStep,
  onStepClick,
}: WizardStepItemProps): React.ReactElement {
  const isCompleted = stepDef.step < currentStep
  const isActive = stepDef.step === currentStep
  const isPending = stepDef.step > currentStep
  const isClickable = isCompleted && onStepClick

  const handleClick = useCallback(() => {
    if (onStepClick && stepDef.step < currentStep) {
      onStepClick(stepDef.step)
    }
  }, [onStepClick, stepDef.step, currentStep])

  const pendingBubbleStyle = useMemo(
    () => ({
      width: 24,
      height: 24,
      borderRadius: '50%',
      backgroundColor: isActive
        ? 'var(--mantine-color-blue-6)'
        : 'var(--mantine-color-default-border)',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      fontSize: 12,
      fontWeight: 600,
      color: isActive ? 'var(--mantine-color-white)' : 'var(--mantine-color-dimmed)',
    }),
    [isActive]
  )

  const navLinkStyles = useMemo(
    () => ({
      root: {
        borderRadius: 'var(--mantine-radius-md)',
        cursor: isClickable ? 'pointer' : isPending ? 'not-allowed' : 'default',
        opacity: isPending ? 0.6 : 1,
        backgroundColor: isActive
          ? 'color-mix(in srgb, var(--mantine-color-blue-6) 15%, transparent)'
          : undefined,
        '&:hover': {
          backgroundColor: isClickable
            ? 'var(--mantine-color-default-hover)'
            : isActive
              ? 'color-mix(in srgb, var(--mantine-color-blue-6) 15%, transparent)'
              : undefined,
        },
      },
      label: {
        fontWeight: isActive ? 600 : 500,
        color: isActive
          ? 'var(--mantine-color-blue-6)'
          : isCompleted
            ? 'var(--mantine-color-green-6)'
            : undefined,
      },
      description: NAV_LINK_DESCRIPTION_STYLE,
    }),
    [isActive, isClickable, isCompleted, isPending]
  )

  const leftSection = isCompleted ? (
    <Box style={COMPLETED_BUBBLE_STYLE}>
      <IconCheck size={14} style={CHECK_ICON_STYLE} aria-hidden="true" />
    </Box>
  ) : (
    <Box style={pendingBubbleStyle}>{stepDef.step}</Box>
  )

  return (
    <NavLink
      label={stepDef.label}
      description={stepDef.description}
      leftSection={leftSection}
      rightSection={undefined}
      active={isActive}
      onClick={handleClick}
      disabled={isPending}
      styles={navLinkStyles}
    />
  )
}

interface WizardStepperProps {
  /** Array of step definitions */
  steps: WizardStepDef[]
  /** Current active step (1-indexed) */
  currentStep: number
  /** Callback when a completed step is clicked */
  onStepClick?: (step: number) => void
}

export function WizardStepper({
  steps,
  currentStep,
  onStepClick,
}: WizardStepperProps): React.ReactElement {
  return (
    <Stack gap="xs" component="nav" aria-label="Wizard progress">
      {steps.length > 0 &&
        steps.map(stepDef => (
          <WizardStepItem
            key={stepDef.step}
            stepDef={stepDef}
            currentStep={currentStep}
            onStepClick={onStepClick}
          />
        ))}
    </Stack>
  )
}
