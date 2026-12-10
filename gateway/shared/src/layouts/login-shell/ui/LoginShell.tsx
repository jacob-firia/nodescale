// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Box, Card, Center, Container, Stack, Text } from '@mantine/core'

const CARD_PADDING = { base: 'lg', sm: 'xl' } as const

const BACKGROUND_STYLE = {
  minHeight: '100vh',
  background:
    'linear-gradient(135deg, light-dark(var(--mantine-color-gray-1), var(--mantine-color-dark-8)) 0%, light-dark(var(--mantine-color-gray-2), var(--mantine-color-dark-9)) 100%)',
} as const

export interface LoginShellProps {
  readonly children: React.ReactNode
  /**
   * Brand wordmark rendered above the tagline: the product's own, such as a
   * `BrandWordmark`. The shell names no product, so every caller passes one.
   */
  readonly wordmark: React.ReactNode
  readonly tagline?: React.ReactNode
  readonly error?: React.ReactNode
  readonly footer?: React.ReactNode
}

export function LoginShell({
  children,
  wordmark,
  tagline,
  error,
  footer,
}: LoginShellProps): React.ReactElement {
  return (
    <Box style={BACKGROUND_STYLE}>
      <Container size="xs" py="xl">
        <Center mih="100vh">
          <Card shadow="xl" p={CARD_PADDING} radius="md" w="100%" maw={400}>
            <Stack gap="lg">
              <Stack gap="xs" align="center">
                {wordmark}
                {tagline ? (
                  <Text size="sm" c="dimmed" ta="center">
                    {tagline}
                  </Text>
                ) : null}
              </Stack>

              {error}

              {children}

              {footer ? (
                <Text size="xs" c="dimmed" ta="center">
                  {footer}
                </Text>
              ) : null}
            </Stack>
          </Card>
        </Center>
      </Container>
    </Box>
  )
}
