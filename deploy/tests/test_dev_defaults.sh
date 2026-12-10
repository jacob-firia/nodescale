#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# README.md's dev-defaults table is true, and complete.
#
#   - Each row's value is what its file sets: `NAME=value` or `NAME="${NAME:-value}"`.
#   - Every insecure default the deploy folder's scripts set (a variable named *DEV_*) has a
#     row, so a new one cannot ship unlisted.
#
#     bash deploy/tests/test_dev_defaults.sh
# shellcheck disable=SC2016,SC2034
set -uo pipefail
DEPLOY="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }

# The table's rows: | `NAME` | `value` | `file` | ...
rows="$(sed -n 's/^| `\([A-Z0-9_]*\)` | `\([^`]*\)` | `\([^`]*\)` |.*/\1 \2 \3/p' "$DEPLOY/README.md")"
check "the README has a dev-defaults table" '[ -n "$rows" ]'
while read -r name value file; do
  [ -n "$name" ] || continue
  check "$name is $value in $file" \
    'grep -Eq "^[[:space:]]*$name=(\"\\\$\\{$name:-)?$value(\\}\")?\$" "$DEPLOY/$file"'
done <<< "$rows"

listed=" $(echo "$rows" | awk '{print $1}' | tr '\n' ' ') "
set_names="$(grep -rhoE '^[[:space:]]*[A-Z0-9_]*DEV_[A-Z0-9_]*=' --include='*.sh' --exclude-dir=tests "$DEPLOY" \
  | tr -d ' =' | sort -u)"
for name in $set_names; do
  check "$name, an insecure default, has a row in the table" '[[ "$listed" == *" $name "* ]]'
done

echo "test_dev_defaults: $fails failed"
[ "$fails" -eq 0 ]
