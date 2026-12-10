// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Skip Link Component
 *
 * WCAG 2.4.1 Level A - Bypass Blocks
 * Allows keyboard users to skip navigation and jump directly to main content.
 */

import { Anchor } from '@mantine/core'
import classes from './skip-link.module.css'

export function SkipLink() {
  return (
    <Anchor
      href="#main-content"
      className={classes.skipLink}
      c="blue.6"
    >
      Skip to main content
    </Anchor>
  )
}
