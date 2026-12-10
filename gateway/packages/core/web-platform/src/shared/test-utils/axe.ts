// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { axe as vitestAxe } from 'vitest-axe'
import { expect } from 'vitest'

/**
 * Run axe accessibility checks on a rendered container element.
 * Call after rendering a component in a test to verify WCAG compliance.
 */
export async function axe(container: Element): Promise<void> {
  const results = await vitestAxe(container)
  expect(results).toHaveNoViolations()
}
