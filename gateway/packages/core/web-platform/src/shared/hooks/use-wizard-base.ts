// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useWizardBase — composable hook for wizard orchestration plumbing.
 *
 * Combines useWizardDraftRestore + useWizardNavigation + store step sync
 * into a single call. Each wizard provides its own canProceedFn and
 * additional state; this hook handles the shared boilerplate.
 */

import { useEffect, useLayoutEffect } from 'react'
import type { StoreApi, UseBoundStore } from 'zustand'
import { useWizardNavigation } from './use-wizard-navigation'
import { useWizardDraftRestore } from './use-wizard-draft-restore'
import type { DraftMetadata } from '../lib/persistence-utils'

/* eslint-disable @typescript-eslint/no-explicit-any -- generic store interface (matches useWizardDraftRestore) */
export interface WizardBaseConfig {
  /** Total number of wizard steps. */
  readonly totalSteps: number
  /** Human-readable feature name for the draft restore prompt. */
  readonly featureName: string
  /** Zustand store used for persistence. */
  readonly store: UseBoundStore<StoreApi<any>>
  /** Selector: does the store have a draft worth restoring? */
  readonly selectHasDraft: (state: any) => boolean
  /** Selector: metadata about the persisted draft (date, step). */
  readonly selectDraftMetadata: (state: any) => DraftMetadata | null | undefined
  /** Action: clear draft state in the store. */
  readonly clearDraft: () => void
  /** Per-step validation: can the user proceed past this step? */
  readonly canProceedFn: (step: number) => boolean
  /** Called when the user completes the final step. */
  readonly onComplete?: () => void
  /** Per-step back validation (optional). */
  readonly canGoBackFn?: (step: number) => boolean
  /** Override the persisted step (e.g. deep-link mode). */
  readonly persistedStepOverride?: number
  /** Action: sync the current step back to the store for persistence. */
  readonly setStep: (step: number) => void
}
/* eslint-enable @typescript-eslint/no-explicit-any */

export interface WizardBaseReturn {
  /** False until draft restore completes (wizard should not render). */
  readonly ready: boolean
  /** Current step number (1-based). */
  readonly currentStep: number
  /** Whether the user can proceed past the current step. */
  readonly canProceed: boolean
  /** Whether the current step is the last one. */
  readonly isLastStep: boolean
  /** Advance to the next step (or call onComplete on last step). */
  readonly handleNext: () => void
  /** Go back one step. */
  readonly handleBack: () => void
  /** Jump to a specific step (only backward). */
  readonly handleStepClick: (step: number) => void
}

export function useWizardBase(config: WizardBaseConfig): WizardBaseReturn {
  const {
    totalSteps,
    featureName,
    store,
    selectHasDraft,
    selectDraftMetadata,
    clearDraft,
    canProceedFn,
    onComplete,
    canGoBackFn,
    persistedStepOverride,
    setStep,
  } = config

  // Draft restore — snapshot-clear-prompt pattern
  const { ready, persistedStep } = useWizardDraftRestore({
    store,
    selectHasDraft,
    selectDraftMetadata,
    clearDraft,
    featureName,
  })

  const effectivePersistedStep = persistedStepOverride ?? persistedStep

  // URL-based step navigation
  const nav = useWizardNavigation({
    totalSteps,
    canProceedFn,
    onComplete,
    canGoBackFn,
    persistedStep: effectivePersistedStep,
  })
  const { currentStep, resetToFirstStep } = nav

  // Sync URL step back to store for persistence
  useEffect(() => {
    setStep(currentStep)
  }, [currentStep, setStep])

  // Once the draft prompt has resolved, if the URL still points past
  // step 1 but the wizard has no draft / step-1 data — and this isn't an
  // intentional deep-link (e.g. recalibration enters at step 4) — snap back to
  // step 1. State-driven, so it covers "Start Fresh", Escape, click-outside,
  // and stale pasted URLs alike. useLayoutEffect runs before paint, avoiding a
  // one-frame flash of the stale step.
  useLayoutEffect(() => {
    if (
      ready &&
      persistedStepOverride == null &&
      currentStep > 1 &&
      !selectHasDraft(store.getState())
    ) {
      resetToFirstStep()
    }
  }, [
    ready,
    persistedStepOverride,
    currentStep,
    resetToFirstStep,
    selectHasDraft,
    store,
  ])

  return {
    ready,
    currentStep,
    canProceed: nav.canProceed,
    isLastStep: currentStep === totalSteps,
    handleNext: nav.handleNext,
    handleBack: nav.handleBack,
    handleStepClick: nav.handleStepClick,
  }
}
