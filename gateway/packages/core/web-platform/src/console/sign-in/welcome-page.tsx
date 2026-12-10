// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Alert, Anchor, Button, PasswordInput, Stack, Text, TextInput } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { BrandWordmark } from '@iot/ui/atoms/brand-wordmark'
import { LoginShell } from '@iot/ui/layouts/login-shell'

import { usePageTitle } from '../../shared/hooks/use-page-title'
import { ApiError } from '../../shared/lib/api-errors'
import { CURRENT_USER_KEY, welcome } from '../session/session'
import type { SignInBrandProps } from './login-page'

/** The shortest password the gateway accepts. */
const MIN_PASSWORD_LENGTH = 8

interface Refusal {
  readonly title: string
  readonly line: string
  /** The code was the problem: the Code field is marked too. */
  readonly code: boolean
}

/**
 * What a refusal means for the person. A wrong, used or expired code all read
 * the same, as the gateway answers them the same; after five wrong codes a
 * minute the right one is refused too, so that refusal marks no field.
 */
export function welcomeRefusal(error: unknown): Refusal {
  const status = error instanceof ApiError ? error.status : 0
  if (status === 401)
    return {
      title: 'That code is not right',
      line: 'Check it with the owner who gave it to you. A code works once and stops after 7 days.',
      code: true,
    }
  if (status === 429) return { title: 'Too many wrong codes', line: 'Wait a minute and try again.', code: false }
  if (status === 400 && error instanceof ApiError && error.detail)
    return { title: 'Password not accepted', line: error.detail, code: false }
  return { title: 'The gateway did not answer', line: 'Try again.', code: false }
}

/**
 * A person an owner added (or reset) sets their own password with the
 * one-time code the owner handed over, and is signed in. The code names the
 * person, so there is no username field.
 */
export function WelcomePage({ brand, tagline }: SignInBrandProps): React.ReactElement {
  usePageTitle('Set your password')
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [refusal, setRefusal] = useState<Refusal | null>(null)
  // The code field stays marked until the person changes the code.
  const [codeMarked, setCodeMarked] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  const mismatch = confirm !== '' && confirm !== password
  const short = password !== '' && password.length < MIN_PASSWORD_LENGTH

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    if (mismatch || short) return
    setSubmitting(true)
    setRefusal(null)
    try {
      await welcome({ code, password, confirm })
      await queryClient.invalidateQueries()
      await queryClient.refetchQueries({ queryKey: CURRENT_USER_KEY })
      navigate('/', { replace: true })
    } catch (err) {
      const r = welcomeRefusal(err)
      setRefusal(r)
      setCodeMarked(r.code)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <LoginShell wordmark={<BrandWordmark brand={brand} size="md" />} tagline={tagline}>
      <form aria-label="Set your password" onSubmit={event => void handleSubmit(event)}>
        <Stack gap="md">
          <Text size="sm">Your gateway's owner gave you a code. Enter it and choose a password to sign in.</Text>
          {refusal && (
            <Alert
              color="red"
              variant="light"
              title={refusal.title}
              icon={<IconAlertTriangle size={18} aria-hidden="true" />}
              styles={{ title: { fontWeight: 700 }, message: { textWrap: 'pretty' } }}
            >
              {refusal.line}
            </Alert>
          )}
          <TextInput
            label="Code"
            placeholder="XXXX-XXXX-XXXX"
            autoComplete="one-time-code"
            value={code}
            error={codeMarked ? 'Wrong code' : undefined}
            styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)' } }}
            onChange={event => {
              setCode(event.currentTarget.value)
              setCodeMarked(false)
            }}
            required
          />
          <PasswordInput
            label="Password"
            description={`At least ${MIN_PASSWORD_LENGTH} characters`}
            autoComplete="new-password"
            value={password}
            error={short ? `Use at least ${MIN_PASSWORD_LENGTH} characters` : undefined}
            onChange={event => setPassword(event.currentTarget.value)}
            required
          />
          <PasswordInput
            label="Confirm password"
            autoComplete="new-password"
            value={confirm}
            error={mismatch ? 'The passwords differ' : undefined}
            onChange={event => setConfirm(event.currentTarget.value)}
            required
          />
          <Button type="submit" fullWidth loading={submitting}>
            Set password and sign in
          </Button>
          <Anchor component={Link} to="/login" size="sm" c="dimmed" ta="center" underline="hover">
            Back to sign in
          </Anchor>
        </Stack>
      </form>
    </LoginShell>
  )
}
