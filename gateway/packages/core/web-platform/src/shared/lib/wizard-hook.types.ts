// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Wizard Hook Types
 *
 * Shared type definitions for wizard navigation hooks.
 */

// ============================================================================
// Navigation Types
// ============================================================================

/**
 * Options for the useWizardNavigation hook
 */
export interface UseWizardNavigationOptions {
  /** Total number of steps in the wizard */
  totalSteps: number
  /** Function to determine if the user can proceed from a given step */
  canProceedFn: (step: number) => boolean
  /** Callback fired when completing the last step */
  onComplete?: () => void
  /** Optional function to determine if user can go back from a given step */
  canGoBackFn?: (step: number) => boolean
  /** Step to restore from store when URL has no ?step= param (draft recovery) */
  persistedStep?: number
}

/**
 * Return value from useWizardNavigation hook
 */
export interface UseWizardNavigationReturn {
  /** Current step number (1-indexed) */
  currentStep: number
  /** Handler to advance to the next step */
  handleNext: () => void
  /** Handler to go back to the previous step */
  handleBack: () => void
  /** Handler for clicking on a specific step in the stepper */
  handleStepClick: (step: number) => void
  /** Whether the user can proceed from the current step */
  canProceed: boolean
  /** Whether the current step is the last step */
  isLastStep: boolean
  /** Whether the user can go back from the current step */
  canGoBack: boolean
  /** Reset navigation to step 1 by stripping the ?step URL param. */
  resetToFirstStep: () => void
}
