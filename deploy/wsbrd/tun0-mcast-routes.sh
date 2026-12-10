#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Multicast routes on tun0, wsbrd's interface: the link- and realm-local all-nodes and
# all-routers groups go to the mesh. entrypoint.sh runs it once tun0 is up.
set -euxo pipefail

# Enable multicast on tun0
ip link set dev tun0 multicast on

# Add/refresh routes (idempotent with 'replace')
ip -6 route replace ff02::1 dev tun0 table local
ip -6 route replace ff02::2 dev tun0 table local
ip -6 route replace ff03::1 dev tun0 table local
ip -6 route replace ff03::2 dev tun0 table local
