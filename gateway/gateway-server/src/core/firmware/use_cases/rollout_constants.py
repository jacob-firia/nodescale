# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Constants for rollout coordination.

The ones a multicast update shares with a rollout (the processor order, the
tick, the commit re-send and the rejoin wait) are in ``src.core.firmware.constants``.
"""

# How long to wait for a node to echo a cleared app.set before clearing again.
# Retrying a failed application goal takes two writes (set "" and then the goal
# again), because the node does not retry a goal that failed until it changes.
APP_CLEAR_RESEND_SEC = 60

# Reboot-grace window for a fed target (a coprocessor): after an acked/high-progress device goes
# offline (it is rebooting into the new firmware and rejoining the Wi-SUN mesh),
# suppress the stall timeout for this many seconds measured from when grace was
# entered. A main SoC reboot takes about 90s; 300s covers a worst-case rejoin
# without masking a firmware fault that delays a rejoin by tens of minutes.
#
# The main SoC's commit reboot uses COMMIT_REJOIN_TIMEOUT_SEC instead: its grace
# is anchored at the commit write rather than at an offline transition, because
# the node is deliberately kept reported ONLINE across that reboot.
REBOOT_GRACE_SEC = 300

# A device that has reached this download progress (percent) is treated as
# "applying an image" and eligible for reboot grace even before the ack lands.
REBOOT_HIGH_PROGRESS_THRESHOLD = 80
