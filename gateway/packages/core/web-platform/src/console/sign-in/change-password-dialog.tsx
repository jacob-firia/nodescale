// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Change password, from the account menu, for every role: the current
 * password, a new one and the new one again. This browser stays signed in;
 * the gateway signs the person's other browsers out, and their agent key
 * keeps working. A wrong current password is that field's error; any other
 * refusal shows above the buttons in the gateway's words. A marked field
 * also tells a screen reader it is invalid (aria-invalid), which Mantine's
 * PasswordInput leaves out.
 */
import { useState, type FormEvent, type ReactElement } from 'react'
import {
  Alert,
  Button,
  Group,
  Modal,
  PasswordInput,
  Stack,
  Text,
  useMatches,
} from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import { useMutation } from '@tanstack/react-query'
import { toast } from 'sonner'

import { zPasswordChangedResponse } from '../../shared/api/generated/zod.gen'
import { mutateResource } from '../../shared/lib/api-client'
import { ApiError } from '../../shared/lib/api-errors'

/** The shortest password the gateway accepts. */
const MIN_PASSWORD_LENGTH = 8

/** The problem type the gateway answers with when the current password is wrong. */
const WRONG_CURRENT = 'urn:problem-type:wrong-current-password'

interface Refusal {
  readonly title: string
  readonly body: string
}

function refusalWords(error: unknown): Refusal {
  if (error instanceof ApiError && error.detail)
    return { title: error.title, body: error.detail }
  return {
    title: 'Not changed',
    body: 'The gateway did not answer. Try again.',
  }
}

export function ChangePasswordDialog({
  onClose,
}: {
  readonly onClose: () => void
}): ReactElement {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [currentError, setCurrentError] = useState<string | undefined>(
    undefined
  )
  const [refused, setRefused] = useState<Refusal | null>(null)
  // On a phone the dialog is the screen's full width with square corners.
  const phone = useMatches({ base: true, sm: false })
  const change = useMutation({
    mutationFn: (v: { currentPassword: string; newPassword: string }) =>
      mutateResource('/me/password', 'POST', zPasswordChangedResponse, v),
  })

  const short = next !== '' && next.length < MIN_PASSWORD_LENGTH
  const mismatch = confirm !== '' && confirm !== next

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault()
    if (short || mismatch) return
    setRefused(null)
    change.mutate(
      { currentPassword: current, newPassword: next },
      {
        onSuccess: () => {
          toast.success('Password changed')
          onClose()
        },
        onError: error => {
          if (error instanceof ApiError && error.type === WRONG_CURRENT)
            setCurrentError(error.detail)
          else setRefused(refusalWords(error))
        },
      }
    )
  }

  return (
    <Modal
      opened
      onClose={onClose}
      title="Change password"
      closeButtonProps={{ 'aria-label': 'Close' }}
      centered
      size={phone ? '100%' : 'md'}
      xOffset={phone ? 0 : undefined}
      radius={phone ? 0 : undefined}
      styles={{
        // Mantine's title has a line height of 1, which clips this size's
        // descenders; 1.3 keeps them in the box.
        title: {
          fontWeight: 600,
          fontSize: 'var(--mantine-font-size-lg)',
          lineHeight: 1.3,
        },
      }}
    >
      <form onSubmit={submit} aria-label="Change password">
        <Stack gap="md">
          <PasswordInput
            label="Current password"
            autoComplete="current-password"
            value={current}
            error={currentError}
            aria-invalid={currentError !== undefined}
            onChange={event => {
              setCurrent(event.currentTarget.value)
              setCurrentError(undefined)
            }}
            required
            data-autofocus
          />
          <PasswordInput
            label="New password"
            description={`At least ${MIN_PASSWORD_LENGTH} characters`}
            autoComplete="new-password"
            value={next}
            error={
              short
                ? `Use at least ${MIN_PASSWORD_LENGTH} characters`
                : undefined
            }
            aria-invalid={short}
            onChange={event => setNext(event.currentTarget.value)}
            required
          />
          <PasswordInput
            label="Confirm new password"
            autoComplete="new-password"
            value={confirm}
            error={mismatch ? 'The passwords differ' : undefined}
            aria-invalid={mismatch}
            onChange={event => setConfirm(event.currentTarget.value)}
            required
          />
          <Text size="sm" c="dimmed">
            Your other signed-in browsers will be signed out. Your agent key
            keeps working.
          </Text>
          {refused && (
            <Alert
              variant="light"
              color="red"
              icon={<IconAlertTriangle size={18} aria-hidden="true" />}
              title={refused.title}
            >
              {refused.body}
            </Alert>
          )}
          <Group justify="flex-end" gap="sm" mt="xs" wrap="nowrap">
            <Button variant="subtle" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" loading={change.isPending}>
              Change password
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}
