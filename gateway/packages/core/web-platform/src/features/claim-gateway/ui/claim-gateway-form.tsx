// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import {
  Alert,
  Button,
  PasswordInput,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import { type FormEvent, useState } from 'react'

import {
  type ClaimError,
  claimError,
  MIN_OWNER_PASSWORD_LENGTH,
  normalizeSetupCode,
} from '../model/claim-errors'

export interface ClaimGatewayValues {
  readonly code: string
  readonly username: string
  readonly password: string
}

export interface ClaimGatewayFormProps {
  /**
   * Send the claim; resolve once the gateway has created the owner and set the
   * session, reject with the API's error otherwise.
   */
  readonly onClaim: (values: ClaimGatewayValues) => Promise<void>
  /** A recovery code issued on a gateway that has an owner. */
  readonly recovery?: boolean
  /** Shown as a "Sign in instead" button when the form replaces a sign-in form. */
  readonly onCancel?: () => void
}

/**
 * Claim a gateway that has no owner yet, or recover an owner, with the
 * one-time setup code issued on the gateway (it is never logged).
 *
 * A refusal shows as an alert with a title and what to do; a wrong code also
 * marks the code field, so the alert points at the field to fix.
 */
export function ClaimGatewayForm({
  onClaim,
  recovery = false,
  onCancel,
}: ClaimGatewayFormProps): React.ReactElement {
  const [code, setCode] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<ClaimError | null>(null)
  // The code field stays marked until the person changes the code.
  const [codeError, setCodeError] = useState<string | undefined>(undefined)
  const [submitting, setSubmitting] = useState(false)

  const mismatch = confirm !== '' && confirm !== password
  const short = password !== '' && password.length < MIN_OWNER_PASSWORD_LENGTH

  async function handleSubmit(
    event: FormEvent<HTMLFormElement>
  ): Promise<void> {
    event.preventDefault()
    if (mismatch || short) return
    setSubmitting(true)
    setError(null)
    try {
      await onClaim({ code: normalizeSetupCode(code), username, password })
    } catch (err) {
      const refusal = claimError(err, recovery ? 'recovery code' : 'setup code')
      setError(refusal)
      setCodeError(refusal.codeError)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <form
      aria-label={recovery ? 'Recover an owner' : 'Claim this gateway'}
      onSubmit={event => void handleSubmit(event)}
    >
      <Stack gap="md">
        <Text size="sm">
          {recovery
            ? 'Enter the recovery code issued on the gateway, and the owner to sign in as with a new password. Every other session ends.'
            : "This gateway has no owner yet. Enter its setup code, and choose the owner's username and password."}
        </Text>
        {error && (
          <Alert
            color="red"
            variant="light"
            title={error.title}
            icon={<IconAlertTriangle size={18} aria-hidden="true" />}
            // A bold title, and balanced wrapping that keeps a short last word
            // off a line of its own.
            styles={{
              title: { fontWeight: 700 },
              message: { textWrap: 'pretty' },
            }}
          >
            {error.line}
          </Alert>
        )}
        <TextInput
          label={recovery ? 'Recovery code' : 'Setup code'}
          placeholder="XXXX-XXXX-XXXX"
          autoComplete="one-time-code"
          value={code}
          error={codeError}
          onChange={event => {
            setCode(event.currentTarget.value)
            setCodeError(undefined)
          }}
          required
        />
        <TextInput
          label="Owner username"
          autoComplete="username"
          value={username}
          onChange={event => setUsername(event.currentTarget.value)}
          required
        />
        <PasswordInput
          label="Password"
          description={`At least ${MIN_OWNER_PASSWORD_LENGTH} characters`}
          autoComplete="new-password"
          value={password}
          error={
            short
              ? `Use at least ${MIN_OWNER_PASSWORD_LENGTH} characters`
              : undefined
          }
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
          {recovery ? 'Recover and sign in' : 'Claim and sign in'}
        </Button>
        {onCancel && (
          <Button variant="subtle" onClick={onCancel}>
            Sign in instead
          </Button>
        )}
      </Stack>
    </form>
  )
}
