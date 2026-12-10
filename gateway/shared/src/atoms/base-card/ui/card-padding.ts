// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { createContext } from 'react'
import type { MantineSpacing } from '@mantine/core'

/**
 * The padding a card takes when its caller names none. A page layout whose
 * cards are its sections (a settings page) gives them its own, larger padding
 * through this; a card resets it for whatever it holds, so a card inside a card
 * keeps the default.
 */
export const CardPaddingContext = createContext<MantineSpacing | undefined>(
  undefined
)
