#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# build-images.sh with a stub docker that records its calls: images stay local
# unless a registry is named, --push without --registry is refused before any
# build, the architecture is checked, labels reach the build, and a bundle's
# manifest carries the digests `docker image inspect` reports.
#
#     bash deploy/tests/test_build_images.sh
# Each check's condition is a string check() evaluates, so its $ expands there.
# shellcheck disable=SC2016,SC2034
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
cat > "$tmp/docker" <<EOF
#!/usr/bin/env bash
echo "\$*" >> "$tmp/calls"
case "\$1 \$2" in
  "image inspect")
    case "\$*" in
      *Architecture*) cat "$tmp/arch" ;;
      *RepoDigests*) r="\${@: -1}"; echo "\${r%:*}@sha256:\$(python3 -c 'import hashlib,sys; print(hashlib.sha256(("pushed " + sys.argv[1]).encode()).hexdigest())' "\$r")" ;;
      *.Id*) echo "sha256:\$(python3 -c 'import hashlib,sys; print(hashlib.sha256(sys.argv[1].encode()).hexdigest())' "\${@: -1}")" ;;
    esac ;;
  "save -o") : > "\$3" ;;
esac
exit 0
EOF
chmod +x "$tmp/docker"
export DOCKER="$tmp/docker"
version="$(tr -d '[:space:]' < "$ROOT/VERSION")"

fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }
run() { : > "$tmp/calls"; echo "${ARCH:-arm64}" > "$tmp/arch"; bash "$ROOT/deploy/build-images.sh" "$@" > "$tmp/out" 2>&1; echo $?; }

rc=$(run --arch arm64)
check "a plain build passes" '[ "$rc" = 0 ]'
check "a plain build leaves out the border routers" '! grep -q -e "wsbrd/Dockerfile" -e "openthread/Dockerfile" "$tmp/calls"'
check "it builds for the named architecture with buildx --load" 'grep -q "^buildx build --platform linux/arm64 .* --load " "$tmp/calls"'
check "the image is named under localhost/, tagged with the version and latest" 'grep -q -- "-t localhost/gateway-server:$version -t localhost/gateway-server:latest " "$tmp/calls"'
check "the version and revision are passed in" 'grep -q -- "--build-arg VERSION=$version " "$tmp/calls" && grep -q -- "--build-arg REVISION=" "$tmp/calls"'
check "nothing is pushed without a registry" '! grep -q "^push" "$tmp/calls"'

rc=$(ARCH=amd64 run --arch amd64 --registry registry.example:5000)
check "a registry only names the images" '[ "$rc" = 0 ] && grep -q -- "-t registry.example:5000/gateway-server:$version " "$tmp/calls" && ! grep -q "^push" "$tmp/calls"'

rc=$(run --arch arm64 --push)
check "--push without --registry is refused before any build" '[ "$rc" = 2 ] && [ ! -s "$tmp/calls" ] && grep -q "needs --registry" "$tmp/out"'

rc=$(run --arch arm64 --registry localhost:5000 --push)
check "--registry with --push pushes both tags" '[ "$rc" = 0 ] && grep -q "^push localhost:5000/gateway-server:$version$" "$tmp/calls" && grep -q "^push localhost:5000/gateway-server:latest$" "$tmp/calls"'

rc=$(ARCH=amd64 run --arch arm64)
check "an image of the wrong architecture fails the build" '[ "$rc" = 2 ] && grep -q "built as amd64, expected arm64" "$tmp/out"'

rc=$(run --arch arm64 --label nodescale-test=1 --label run=x)
check "labels reach the build" '[ "$rc" = 0 ] && grep -q -- "--label nodescale-test=1 --label run=x " "$tmp/calls"'
rc=$(run --arch arm64 --label nolabel)
check "a label without = is refused" '[ "$rc" = 2 ]'

rc=$(run --arch arm64 --border-routers)
check "--border-routers adds wisun-br and openthread, after the others" '[ "$rc" = 0 ] && [ "$(sed -n "s/.* -t localhost\/\([a-z-]*\):$version .*/\1/p" "$tmp/calls" | tr "\n" " ")" = "gateway-server caddy tftpd-hpa agent-host wisun-br openthread " ] && grep -q -- "-f $ROOT/deploy/wsbrd/Dockerfile " "$tmp/calls" && grep -q -- "-f $ROOT/deploy/openthread/Dockerfile " "$tmp/calls"'

rc=$(run --arch riscv)
check "an unknown architecture is refused" '[ "$rc" = 2 ]'

rc=$(run --arch arm64 --bundle "$tmp/bundle")
want="sha256:$(python3 -c 'import hashlib,sys; print(hashlib.sha256(sys.argv[1].encode()).hexdigest())' "localhost/gateway-server:$version")"
check "a bundle saves the images" '[ "$rc" = 0 ] && grep -q "^save -o $tmp/bundle/images.tar localhost/gateway-server:$version localhost/gateway-server:latest localhost/caddy:$version localhost/caddy:latest localhost/tftpd-hpa:$version localhost/tftpd-hpa:latest localhost/agent-host:$version localhost/agent-host:latest$" "$tmp/calls"'
check "each image is built from its own Dockerfile" 'grep -q -- "-f $ROOT/deploy/caddy/Dockerfile " "$tmp/calls" && grep -q -- "-f $ROOT/deploy/tftpd/Dockerfile " "$tmp/calls"'
check "the bundle manifest is JSON with images.tar's SHA-256 and the inspected digest" 'python3 -c "
import hashlib, json, sys
m = json.load(open(sys.argv[1]))
assert m[\"images_sha256\"] == hashlib.sha256(open(sys.argv[1].replace(\"manifest.json\", \"images.tar\"), \"rb\").read()).hexdigest()
assert m[\"format\"] == \"gateway-release-bundle/1\" and m[\"arch\"] == \"arm64\" and m[\"version\"] == sys.argv[2]
assert [i[\"name\"] for i in m[\"images\"]] == [\"gateway-server\", \"caddy\", \"tftpd-hpa\", \"agent-host\"]
assert m[\"images\"][0] == {\"name\": \"gateway-server\", \"ref\": \"localhost/gateway-server:\" + sys.argv[2], \"digest\": sys.argv[3]}
" "$tmp/bundle/manifest.json" "$version" "$want"'

rc=$(run --arch arm64 --manifest "$tmp/release.json")
check "--manifest without --push is refused before any build" '[ "$rc" = 2 ] && [ ! -s "$tmp/calls" ] && grep -q "needs --push" "$tmp/out"'

rc=$(ARCH=amd64 run --arch amd64 --registry registry.example:5000/im --push --manifest "$tmp/release.json")
want="sha256:$(python3 -c 'import hashlib,sys; print(hashlib.sha256(("pushed " + sys.argv[1]).encode()).hexdigest())' "registry.example:5000/im/caddy:$version")"
check "--push --manifest writes a gateway-release/1 manifest of the pushed digests" '[ "$rc" = 0 ] && python3 -c "
import json, sys
m = json.load(open(sys.argv[1]))
assert m[\"format\"] == \"gateway-release/1\" and m[\"arch\"] == \"amd64\" and m[\"version\"] == sys.argv[2]
assert [i[\"name\"] for i in m[\"images\"]] == [\"gateway-server\", \"caddy\", \"tftpd-hpa\", \"agent-host\"]
assert m[\"images\"][1] == {\"name\": \"caddy\", \"ref\": \"registry.example:5000/im/caddy:\" + sys.argv[2], \"digest\": sys.argv[3]}
" "$tmp/release.json" "$version" "$want"'

echo "test_build_images: $fails failed"
[ "$fails" -eq 0 ]
