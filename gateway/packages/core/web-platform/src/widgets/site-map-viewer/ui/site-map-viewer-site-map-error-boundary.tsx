// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * MapErrorBoundary Component
 *
 * Error boundary specifically for the map component to handle
 * Leaflet initialization errors gracefully.
 */

import React from 'react'
import { Alert, Button, Center, Stack, Text, Title } from '@mantine/core'
import { IconAlertCircle } from '@tabler/icons-react'
import { reloadApp } from '../../../shared/lib/reload-app'

interface Props {
  children: React.ReactNode
}

interface State {
  hasError: boolean
  error: Error | null
}

export class MapErrorBoundary extends React.Component<Props, State> {
  constructor(props: Props) {
    super(props)
    this.state = { hasError: false, error: null }
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error }
  }

  override componentDidCatch(error: Error, errorInfo: React.ErrorInfo): void {
    console.error('[MapErrorBoundary] Map failed to load:', error, errorInfo)
  }

  handleReload = (): void => {
    // Keeps the base path: a bare reload in a framed console would load the
    // host page's own app in the frame.
    reloadApp()
  }

  override render(): React.ReactNode {
    if (this.state.hasError) {
      return (
        <Center h="100%">
          <Stack align="center" gap="md" maw={400}>
            <Alert
              color="red"
              icon={<IconAlertCircle size={24} aria-hidden="true" />}
            >
              <Title order={5}>Map failed to load</Title>
              <Text size="sm">
                {this.state.error?.message ?? 'An unexpected error occurred'}
              </Text>
            </Alert>
            <Button
              type="button"
              variant="filled"
              size="md"
              onClick={this.handleReload}
            >
              Reload Page
            </Button>
          </Stack>
        </Center>
      )
    }

    return this.props.children
  }
}
