#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# cloud-init/user-data.example.yaml is valid cloud-config: `cloud-init schema --config-file` in a
# Debian 13 container, with Debian's cloud-init. Also checks that its runcmd runs install.sh with
# a bundle and a release key.
#
#     bash deploy/tests/test_cloud_init.sh
#
# Needs a Docker that can pull debian:13-slim and reach Debian's apt mirrors. The container
# carries the labels in NODESCALE_LABELS (default: --label nodescale-test=1) and is removed with
# --rm.
# Each check's condition is a string check() evaluates, so its $ expands there.
# shellcheck disable=SC2016,SC2034,SC2001
set -uo pipefail
DEPLOY="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXAMPLE="$DEPLOY/cloud-init/user-data.example.yaml"
read -r -a labels <<< "${NODESCALE_LABELS:---label nodescale-test=1}"
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }

check "the example's runcmd runs install.sh with a bundle and a release key" \
  'grep -q "nodescale/deploy/install.sh" "$EXAMPLE" && grep -q -- "- --bundle" "$EXAMPLE" && grep -q -- "- --release-key" "$EXAMPLE"'
out="$(docker run --rm "${labels[@]}" -v "$EXAMPLE:/user-data.yaml:ro" \
  debian:13-slim@sha256:a72b4433de1cf7d6bae0c4cee74d0547f58601a643b3375f070c51600d63b6b2 bash -c '
    apt-get update -qq > /dev/null && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends cloud-init > /dev/null 2>&1 &&
    cloud-init --version 2>&1 && cloud-init schema --config-file /user-data.yaml 2>&1' 2>&1)"
rc=$?
sed 's/^/     /' <<< "$out"
check "cloud-init schema --config-file accepts it" '[ "$rc" = 0 ] && grep -Eqi "^valid" <<< "$out"'

echo "test_cloud_init: $fails failed"
[ "$fails" -eq 0 ]
