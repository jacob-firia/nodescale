// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Connect an agent: where Claude connects to this gateway, and the signed-in
 * person's own agent key, which lets Claude use the gateway as them.
 */
import type { ReactElement } from 'react'
import { ConnectAgent } from '../../widgets/connect-agent'
import { PageHeading } from '../../shared/ui/page-heading'
import { usePageTitle } from '../../shared/hooks'

import { FormColumn } from '../../shared/ui/form-column'

export function ConnectAgentPage(): ReactElement {
  usePageTitle('Connect an Agent')
  return (
    <FormColumn>
      <PageHeading title="Connect an Agent" />
      <ConnectAgent />
    </FormColumn>
  )
}
