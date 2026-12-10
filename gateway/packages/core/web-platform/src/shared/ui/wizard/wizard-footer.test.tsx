// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Unit tests for the shared WizardFooter's last-step submit. The footer
 * submit is every wizard's final action button (commissioning's Commission
 * Device, the fleet wizard's Send) — it must always render on the last
 * step, beside Back, and honor the disabled/loading gates. There is no way
 * to hide it: no wizard surfaces an in-content duplicate of the footer submit.
 */

import { describe, test, expect, afterEach } from 'vitest'
import {
  renderWithProviders,
  screen,
  cleanup,
} from '../../test-utils/render'
import { WizardFooter } from './wizard-footer'

afterEach(() => {
  cleanup()
})

const BASE_PROPS = {
  currentStep: 3,
  totalSteps: 3,
  canProceed: true,
  onNext: () => {},
  onBack: () => {},
  buttonSize: 'sm',
  submitLabel: 'Commission Device',
  nextLabel: 'Next',
} as const

describe('WizardFooter last-step submit', () => {
  describe('desktop', () => {
    test('renders the submit beside Back on the last step', () => {
      renderWithProviders(<WizardFooter {...BASE_PROPS} isMobile={false} />)
      expect(
        screen.getByRole('button', { name: /commission device/i })
      ).toBeTruthy()
      expect(screen.getByRole('button', { name: /back/i })).toBeTruthy()
    })

    test('renders Next, not the submit, on non-last steps', () => {
      renderWithProviders(
        <WizardFooter
          {...BASE_PROPS}
          currentStep={2}
          totalSteps={3}
          isMobile={false}
        />
      )
      expect(screen.getByRole('button', { name: /next/i })).toBeTruthy()
      expect(
        screen.queryByRole('button', { name: /commission device/i })
      ).toBeNull()
    })

    test('disables the submit when the step gate fails', () => {
      renderWithProviders(
        <WizardFooter {...BASE_PROPS} canProceed={false} isMobile={false} />
      )
      const submit = screen.getByRole('button', {
        name: /commission device/i,
      })
      expect(submit.hasAttribute('disabled')).toBe(true)
    })

    test('shows the in-flight label while submitting', () => {
      renderWithProviders(
        <WizardFooter {...BASE_PROPS} isSubmitting isMobile={false} />
      )
      expect(screen.getByRole('button', { name: /processing/i })).toBeTruthy()
    })
  })

  describe('mobile', () => {
    test('renders the submit beside Back on the last step', () => {
      renderWithProviders(<WizardFooter {...BASE_PROPS} isMobile />)
      expect(
        screen.getByRole('button', { name: /commission device/i })
      ).toBeTruthy()
      expect(screen.getByRole('button', { name: /back/i })).toBeTruthy()
    })

    test('renders Next, not the submit, on non-last steps', () => {
      renderWithProviders(
        <WizardFooter {...BASE_PROPS} currentStep={2} totalSteps={3} isMobile />
      )
      expect(screen.getByRole('button', { name: /next/i })).toBeTruthy()
      expect(
        screen.queryByRole('button', { name: /commission device/i })
      ).toBeNull()
    })

    test('disables the submit when the step gate fails', () => {
      renderWithProviders(
        <WizardFooter {...BASE_PROPS} canProceed={false} isMobile />
      )
      const submit = screen.getByRole('button', {
        name: /commission device/i,
      })
      expect(submit.hasAttribute('disabled')).toBe(true)
    })
  })
})
