// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { ProfileMenu } from './profile-menu'
import { useProfileMenu } from './use-profile-menu'

export function ProfileMenuConnected() {
  const vm = useProfileMenu()
  return <ProfileMenu {...vm} />
}
