// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Users page's calls to the gateway. Every change sends back the
 * person's `version` from the list, so a change to a record someone else
 * changed since is refused (409) rather than silently overwriting theirs;
 * after any change, or any refusal, the list is fetched again.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { z } from 'zod'
import {
  zIssuedCodeResponse,
  zPeopleResponse,
  zPerson,
  zPersonRemovedResponse,
} from '../../shared/api/generated/zod.gen'
import type { Person } from '../../shared/api/generated/types.gen'
import { fetchResource, mutateResource } from '../../shared/lib'

import type { PersonRole } from './users.rules'

export const peopleKeys = {
  all: ['people'] as const,
  list: () => [...peopleKeys.all, 'list'] as const,
}

function personPath(person: Pick<Person, 'username' | 'version'>, tail = ''): string {
  return `/users/${encodeURIComponent(person.username)}${tail}?version=${encodeURIComponent(person.version)}`
}

export function usePeople(enabled = true) {
  return useQuery({
    queryKey: peopleKeys.list(),
    queryFn: async () => (await fetchResource('/users', zPeopleResponse)).users,
    enabled,
  })
}

/** A mutation that refetches the list whether it succeeds or is refused. */
function usePeopleMutation<V, R>(fn: (v: V) => Promise<R>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSettled: () => queryClient.invalidateQueries({ queryKey: peopleKeys.all }),
  })
}

/** Add a person; the gateway answers with their one-time code, shown once. */
export function useAddPerson() {
  return usePeopleMutation((v: { displayName: string; username: string; role: PersonRole }) =>
    mutateResource('/users', 'POST', zIssuedCodeResponse, v)
  )
}

export function useChangeRole() {
  return usePeopleMutation((v: { person: Person; role: PersonRole }) =>
    mutateResource(personPath(v.person), 'PATCH', zPerson, { role: v.role })
  )
}

export function useRemovePerson() {
  return usePeopleMutation((person: Person) =>
    mutateResource(personPath(person), 'DELETE', zPersonRemovedResponse)
  )
}

export function useResetPassword() {
  return usePeopleMutation((person: Person) =>
    mutateResource(personPath(person, '/reset'), 'POST', zIssuedCodeResponse)
  )
}

export function useTurnOffKey() {
  return usePeopleMutation((person: Person) =>
    mutateResource(`/users/${encodeURIComponent(person.username)}/agent-key`, 'DELETE', z.unknown())
  )
}
