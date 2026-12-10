// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useWizardNavigation
 *
 * Shared hook for URL-based wizard step navigation.
 * Reads/writes the current step from URL search params (?step=N).
 */

import { useMemo, useCallback, useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import type {
  UseWizardNavigationOptions,
  UseWizardNavigationReturn,
} from '../lib/wizard-hook.types'

/**
 * Hook for managing wizard step navigation via URL search params.
 *
 * @example
 * ```tsx
 * const { currentStep, handleNext, handleBack, canProceed } = useWizardNavigation({
 *   totalSteps: 6,
 *   canProceedFn: (step) => {
 *     switch (step) {
 *       case 1: return hasSelection
 *       case 2: return isFormValid
 *       default: return false
 *     }
 *   },
 *   onComplete: () => setShowConfirmDialog(true),
 * })
 * ```
 */
export function useWizardNavigation({
  totalSteps,
  canProceedFn,
  onComplete,
  canGoBackFn,
  persistedStep,
}: UseWizardNavigationOptions): UseWizardNavigationReturn {
  const [searchParams, setSearchParams] = useSearchParams()

  // Restore persisted step to URL on mount (draft recovery).
  // Only fires once, only when URL has no ?step= param, and only when
  // the persisted step is > 1 (step 1 is the default anyway).
  const hasRestoredRef = useRef(false)
  useEffect(() => {
    if (
      !hasRestoredRef.current &&
      persistedStep &&
      persistedStep > 1 &&
      persistedStep <= totalSteps &&
      !searchParams.has('step')
    ) {
      hasRestoredRef.current = true
      setSearchParams({ step: String(persistedStep) }, { replace: true })
    }
  }, [persistedStep, totalSteps, searchParams, setSearchParams])

  // Parse current step from URL, validate bounds
  const currentStep = useMemo(() => {
    const urlStep = parseInt(searchParams.get('step') || '1', 10)
    return urlStep >= 1 && urlStep <= totalSteps ? urlStep : 1
  }, [searchParams, totalSteps])

  const isLastStep = currentStep === totalSteps
  const canProceed = canProceedFn(currentStep)
  const canGoBack =
    currentStep > 1 && (canGoBackFn ? canGoBackFn(currentStep) : true)

  const handleNext = useCallback(() => {
    if (currentStep < totalSteps) {
      setSearchParams({ step: String(currentStep + 1) })
    } else if (onComplete) {
      onComplete()
    }
  }, [currentStep, totalSteps, setSearchParams, onComplete])

  const handleBack = useCallback(() => {
    if (canGoBack) {
      setSearchParams({ step: String(currentStep - 1) })
    }
  }, [currentStep, canGoBack, setSearchParams])

  // Only allow clicking on completed (earlier) steps
  const handleStepClick = useCallback(
    (step: number) => {
      if (step >= 1 && step < currentStep) {
        setSearchParams({ step: String(step) })
      }
    },
    [currentStep, setSearchParams]
  )

  // Snap back to step 1 by stripping the ?step param (replace — no
  // history entry). Preserves any other query params (e.g. a deep-link's
  // ?deviceId=).
  const resetToFirstStep = useCallback(() => {
    setSearchParams(
      prev => {
        const next = new URLSearchParams(prev)
        next.delete('step')
        return next
      },
      { replace: true }
    )
  }, [setSearchParams])

  return {
    currentStep,
    handleNext,
    handleBack,
    handleStepClick,
    canProceed,
    isLastStep,
    canGoBack,
    resetToFirstStep,
  }
}
