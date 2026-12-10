// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Alert, Button, Group, Text, Title } from '@mantine/core'
import { IconAlertCircle } from '@tabler/icons-react'
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { isChunkLoadError, reloadApp } from '../lib/reload-app'
import { reportError } from '../lib/error-reporter'

interface Props {
  children: ReactNode
}

interface State {
  hasError: boolean
  error: Error | null
}

export class FeatureErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, error: null }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error }
  }

  // A widget-level error renders a fallback and is also reported, so this
  // (most-used) tier does not swallow errors silently. The report reaches only
  // a product that registered a reporter; see error-reporter.ts.
  componentDidCatch(error: Error, errorInfo: ErrorInfo): void {
    const isChunk = isChunkLoadError(error)
    console.error('FeatureErrorBoundary caught error:', error, errorInfo)
    reportError(error, {
      boundary: 'feature',
      isChunkLoadError: isChunk,
      componentStack: errorInfo.componentStack,
    })
  }

  handleReset = (): void => {
    this.setState({ hasError: false, error: null })
  }

  render(): ReactNode {
    if (this.state.hasError) {
      const isChunk = isChunkLoadError(this.state.error)
      return (
        <Alert color="red" icon={<IconAlertCircle size={20} />}>
          <Group justify="space-between" align="flex-start" wrap="nowrap">
            <div>
              <Title order={5}>
                {isChunk
                  ? 'A newer version is available'
                  : 'Something went wrong'}
              </Title>
              <Text size="sm">
                {isChunk
                  ? 'This section could not load because the gateway was updated.'
                  : this.state.error?.message}
              </Text>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={isChunk ? reloadApp : this.handleReset}
            >
              {isChunk ? 'Reload' : 'Try again'}
            </Button>
          </Group>
        </Alert>
      )
    }
    return this.props.children
  }
}
