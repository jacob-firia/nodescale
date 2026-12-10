#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# A release bundle restores the images it lists: each image is removed, the
# bundle's images.tar is loaded, and every image is back under its tag with the
# digest manifest.json records.
#
#     bash deploy/tests/test_bundle_roundtrip.sh <bundle folder>
#
# It removes the bundle's images from the local Docker first, so run it only on
# images the bundle was just built from. Environment: DOCKER (default docker).
set -euo pipefail
[[ $# -eq 1 ]] || { echo "usage: $0 <bundle folder>" >&2; exit 2; }
bundle=$1
DOCKER="${DOCKER:-docker}"
pairs=$(python3 -c '
import json, sys
m = json.load(open(sys.argv[1]))
assert m["format"] == "gateway-release-bundle/1", m["format"]
for image in m["images"]:
    print(image["ref"], image["digest"])
' "$bundle/manifest.json")

while read -r ref digest; do
  have=$("$DOCKER" image inspect --format '{{.Id}}' "$ref")
  [[ "$have" == "$digest" ]] || { echo "FAIL $ref is $have before the round trip, manifest says $digest" >&2; exit 1; }
  "$DOCKER" image rm "$ref" >/dev/null
done <<< "$pairs"

"$DOCKER" load -i "$bundle/images.tar" >/dev/null
while read -r ref digest; do
  have=$("$DOCKER" image inspect --format '{{.Id}}' "$ref")
  [[ "$have" == "$digest" ]] || { echo "FAIL $ref loaded as $have, manifest says $digest" >&2; exit 1; }
  echo "ok   $ref restored with digest $digest"
done <<< "$pairs"
