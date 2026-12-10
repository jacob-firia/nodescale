#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# wsbrd/Dockerfile builds an image with no certificate or key in it, read from the file with no
# Docker (test_border_routers.sh looks inside the built image).
#
#   - wisun-br-linux's `ninja install` puts its published example certificates and keys in
#     /usr/local/share/doc/wsbrd/examples/, and the runtime stage copies /usr/local: the step
#     that runs it must delete every *.pem and *.key under /usr/local.
#   - No COPY brings in an example certificate or key from the source tree.
#   - --self-test: each check fails on a Dockerfile that breaks it.
#
#     bash deploy/tests/test_wsbrd_dockerfile.sh [--self-test]
# shellcheck disable=SC2016
set -uo pipefail
DEPLOY="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# The Dockerfile's instructions, one per line, continuation lines joined.
instructions() { awk '{ if (sub(/\\$/, "")) { line = line $0 } else { print line $0; line = "" } }' "$1"; }

# scan <dockerfile>: prints one line per broken rule; nothing when the file keeps them all.
scan() {
  local steps
  steps="$(instructions "$1")"
  grep -E '^RUN .*ninja -C build install' <<< "$steps" \
    | grep -qF "find /usr/local \( -name '*.pem' -o -name '*.key' \) -print -delete" \
    || echo "the step that runs ninja install does not delete every *.pem and *.key under /usr/local"
  if grep -E '^COPY ' <<< "$steps" | grep -qE 'examples/|\.pem|\.key'; then
    echo "a COPY brings in a certificate or key"
  fi
}

if [ "${1:-}" = "--self-test" ]; then
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  fails=0
  sed -e 's/^RUN ninja -C build install \\$/RUN ninja -C build install/' -e '/-print -delete$/d' \
    "$DEPLOY/wsbrd/Dockerfile" > "$tmp/no-delete"
  printf 'COPY --from=builder /src/certs/border-router.key /config/\n' \
    | cat "$DEPLOY/wsbrd/Dockerfile" - > "$tmp/copy"
  for case in no-delete:"does not delete" copy:"a COPY brings in"; do
    file="${case%%:*}" want="${case#*:}"
    if scan "$tmp/$file" | grep -q "$want"; then echo "ok   self-test: $file is caught"
    else echo "FAIL self-test: $file is not caught"; fails=$((fails + 1)); fi
  done
  echo "test_wsbrd_dockerfile --self-test: $fails failed"
  [ "$fails" -eq 0 ]
  exit
fi

broken="$(scan "$DEPLOY/wsbrd/Dockerfile")"
if [ -z "$broken" ]; then
  echo "ok   wsbrd/Dockerfile leaves no certificate or key in the image"
  echo "test_wsbrd_dockerfile: 0 failed"
else
  while IFS= read -r line; do echo "FAIL $line"; done <<< "$broken"
  echo "test_wsbrd_dockerfile: $(wc -l <<< "$broken" | tr -d ' ') failed"
  exit 1
fi
