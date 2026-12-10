// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Alert, Anchor, Button, PasswordInput, Stack, TextInput } from '@mantine/core'
import {
  claimGateway,
  ClaimGatewayForm,
  setupStatusKey,
  useSetupStatus,
} from '../../features/claim-gateway'
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Link, type Location, useLocation, useNavigate } from 'react-router-dom'
import { BrandWordmark } from '@iot/ui/atoms/brand-wordmark'
import { LoginShell } from '@iot/ui/layouts/login-shell'
import type { BrandConfig } from '@iot/ui/theme'

import { usePageTitle } from '../../shared/hooks/use-page-title'
import { CURRENT_USER_KEY, isUnauthorizedError, login } from '../session/session'

/** What the sign-in screens show above their form: the brand's wordmark and a tagline. */
export interface SignInBrandProps {
  readonly brand: BrandConfig
  readonly tagline: string
}

/**
 * Sign in to the gateway, then return to the page that asked for it. The
 * shared `LoginShell` carries the brand's wordmark in its wordmark slot.
 *
 * A gateway with no owner yet shows the claim form instead: its first owner
 * signs in with a setup code issued on the gateway. On a claimed gateway
 * where a host issued a recovery code, a link opens the same form.
 */
export function LoginPage({ brand, tagline }: SignInBrandProps): React.ReactElement {
  usePageTitle('Sign in')
  const navigate = useNavigate()
  const location = useLocation()
  const queryClient = useQueryClient()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [recovering, setRecovering] = useState(false)
  const setup = useSetupStatus()
  const unclaimed = setup.data?.claimed === false

  const from = (location.state as { from?: Location } | null)?.from
  const destination = from ? `${from.pathname}${from.search}` : '/'

  async function signedIn(): Promise<void> {
    // Every query that failed without a session asks again with one.
    await queryClient.invalidateQueries()
    await queryClient.refetchQueries({ queryKey: CURRENT_USER_KEY })
    navigate(destination, { replace: true })
  }

  async function handleClaim(values: {
    code: string
    username: string
    password: string
  }): Promise<void> {
    await claimGateway(values)
    queryClient.removeQueries({ queryKey: setupStatusKey })
    await signedIn()
  }

  async function handleSubmit(
    event: FormEvent<HTMLFormElement>
  ): Promise<void> {
    event.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      await login(username, password)
      await signedIn()
    } catch (err) {
      setError(
        isUnauthorizedError(err)
          ? 'Wrong username or password.'
          : 'The gateway did not answer. Try again.'
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <LoginShell
      wordmark={<BrandWordmark brand={brand} size="md" />}
      tagline={tagline}
    >
      {unclaimed || recovering ? (
        <ClaimGatewayForm
          onClaim={handleClaim}
          recovery={!unclaimed}
          onCancel={unclaimed ? undefined : () => setRecovering(false)}
        />
      ) : (
        <form onSubmit={event => void handleSubmit(event)}>
          <Stack gap="md">
            {error && (
              <Alert color="red" variant="light">
                {error}
              </Alert>
            )}
            <TextInput
              label="Username"
              autoComplete="username"
              value={username}
              onChange={event => setUsername(event.currentTarget.value)}
              required
            />
            <PasswordInput
              label="Password"
              autoComplete="current-password"
              value={password}
              onChange={event => setPassword(event.currentTarget.value)}
              required
            />
            <Button type="submit" fullWidth loading={submitting}>
              Sign in
            </Button>
            {setup.data?.recoveryPending && (
              <Button variant="subtle" onClick={() => setRecovering(true)}>
                Use a recovery code
              </Button>
            )}
            <Anchor component={Link} to="/welcome" size="sm" c="dimmed" ta="center" underline="hover">
              I have a code
            </Anchor>
          </Stack>
        </form>
      )}
    </LoginShell>
  )
}
