#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Nothing a stranger builds or installs may default to a hosted service: no
# cloud project, registry, VPN or cloud CLI is named under deploy/ or in the
# gateway-server image's Dockerfile. Someone who wants one passes it in.
#
#     bash deploy/tests/test_no_hosted_defaults.sh           check the tree
#     bash deploy/tests/test_no_hosted_defaults.sh --self-test
#
# --self-test plants each word in a copy of the scanned files and checks that
# the scan fails on every one, then that it passes on the unplanted copy.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SELF="deploy/tests/test_no_hosted_defaults.sh"
# Examples of the categories above (a hosted package registry, a VPN service,
# a cloud CLI), not a list of any one operator's stack; add others as needed.
# Split so this file does not match itself if it is ever scanned.
WORDS=("pkg"".dev" "tail""scale" "g""cloud")

# scan <root>: print every match under <root>/deploy and in the Dockerfile.
scan() {
  local root=$1 pattern
  pattern=$(IFS='|'; echo "${WORDS[*]}")
  {
    find "$root/deploy" -type f ! -path "$root/$SELF" -print0
    [ -f "$root/gateway/gateway-server/Dockerfile" ] && printf '%s\0' "$root/gateway/gateway-server/Dockerfile"
  } | xargs -0 grep -niE "$pattern" /dev/null
}

if [ "${1-}" = --self-test ]; then
  tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
  fails=0
  mkdir -p "$tmp/deploy" "$tmp/gateway/gateway-server"
  cp -R "$ROOT/deploy/." "$tmp/deploy/"
  cp "$ROOT/gateway/gateway-server/Dockerfile" "$tmp/gateway/gateway-server/Dockerfile"
  if scan "$tmp" >/dev/null; then echo "FAIL the unplanted copy matches"; fails=$((fails + 1)); else echo "ok   the unplanted copy passes"; fi
  for word in "${WORDS[@]}"; do
    for target in deploy/planted.sh gateway/gateway-server/Dockerfile; do
      cp -R "$tmp" "$tmp.p"
      echo "REGISTRY=example-$word-default" >> "$tmp.p/$target"
      if scan "$tmp.p" >/dev/null; then echo "ok   a planted $word in $target fails"; else echo "FAIL a planted $word in $target passes"; fails=$((fails + 1)); fi
      rm -rf "$tmp.p"
    done
  done
  echo "test_no_hosted_defaults --self-test: $fails failed"
  [ "$fails" -eq 0 ]
  exit
fi

if found=$(scan "$ROOT"); then
  echo "Hosted-service defaults found (pass these in, never default to them):" >&2
  echo "$found" >&2
  exit 1
fi
echo "test_no_hosted_defaults: none found"
