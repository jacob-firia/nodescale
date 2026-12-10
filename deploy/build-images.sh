#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# build-images.sh — build the gateway's container images for one architecture.
#
# Usage:
#   deploy/build-images.sh [--arch arm64|amd64] [--registry REGISTRY [--push]]
#                          [--manifest FILE] [--bundle OUT] [--border-routers]
#                          [--label KEY=VALUE]...
#
#   --arch      the target architecture (default: this machine's)
#   --registry  name the images REGISTRY/<image> instead of localhost/<image>;
#               nothing is pushed unless --push is given too
#   --push      push the built images to --registry (refused without it)
#   --manifest  with --push: write a release manifest to FILE ("gateway-release/1":
#               the version, the architecture, and each image's name, reference and
#               registry digest). Served at an https:// URL, it is what
#               `nodescale-gateway update --manifest` (deploy/host/) pulls a release by
#   --bundle    write a release bundle to the folder OUT: images.tar (docker
#               save of every image, under its version tag and latest) and
#               manifest.json (images.tar's SHA-256 and each image's name and
#               digest, so a signature over it covers the images too), so a gateway can
#               be installed or updated with no registry; `docker load -i
#               OUT/images.tar` restores the images
#   --border-routers
#               also build the border routers, wisun-br (Wi-SUN) and openthread
#               (Thread), from their upstream sources: each takes minutes on
#               its own architecture and about an hour under emulation
#   --label     add an image label (repeatable), e.g. for a test run's cleanup
#
# Images are tagged with the version in VERSION at the repository root, which
# is also their OCI version label, and with `latest`, which the compose file
# runs when no tag is pinned. With no registry they are named localhost/<image>,
# the convention for a locally built image: an unqualified name such as `caddy`
# would be Docker Hub's image of that name, and localhost/ is never pulled from
# anywhere. Everything is built from this repository alone; there is no default
# registry and no hosted service.
#
# Images: gateway-server, caddy, tftpd-hpa, agent-host; with --border-routers, wisun-br and
# openthread too.
#
# Builds use `docker buildx build --load`, on the builder BUILDX_BUILDER names
# (buildx's own variable) or the default one.
#
# Environment: DOCKER (default docker), for tests.
set -euo pipefail

usage() { sed -n '2,/^set -euo/{/^set -euo/d;s/^# \{0,1\}//;p;}' "$0" >&2; exit 2; }
die() { echo "build-images: $*" >&2; exit 2; }

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DOCKER="${DOCKER:-docker}"
# Source maps are uploaded nowhere from this repository; the console's are
# stripped from the image. Exported so a wrapper that would upload them skips.
export SKIP_SOURCEMAPS=1

case "$(uname -m)" in
  arm64 | aarch64) arch=arm64 ;;
  x86_64 | amd64) arch=amd64 ;;
  *) arch="" ;;
esac
registry="" push=false manifest="" bundle="" border_routers=false labels=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --arch) arch="${2:-}"; shift 2 || usage ;;
    --registry) registry="${2:-}"; shift 2 || usage; [[ -n "$registry" ]] || die "--registry needs a value" ;;
    --push) push=true; shift ;;
    --manifest) manifest="${2:-}"; shift 2 || usage; [[ -n "$manifest" ]] || die "--manifest needs a file" ;;
    --bundle) bundle="${2:-}"; shift 2 || usage; [[ -n "$bundle" ]] || die "--bundle needs a folder" ;;
    --border-routers) border_routers=true; shift ;;
    --label) [[ "${2:-}" == *=* ]] || die "--label needs KEY=VALUE"; labels+=(--label "$2"); shift 2 ;;
    -h | --help) usage ;;
    *) die "unknown option $1 (see --help)" ;;
  esac
done
case "$arch" in arm64 | amd64) ;; *) die "--arch must be arm64 or amd64" ;; esac
if $push && [[ -z "$registry" ]]; then die "--push needs --registry: images are never pushed to a default"; fi
if [[ -n "$manifest" ]] && ! $push; then die "--manifest needs --push: it records the digests the registry gave"; fi

version="$(tr -d '[:space:]' < "$ROOT/VERSION")"
[[ -n "$version" ]] || die "VERSION is empty"
# A tag cannot hold '+' (a version's build metadata); the label keeps it.
tag="${version//+/_}"
revision="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
registry="${registry%/}"
prefix="${registry:-localhost}/"

# name|Dockerfile, relative to the repository root, which is every build's context.
IMAGES=(
  "gateway-server|gateway/gateway-server/Dockerfile"
  "caddy|deploy/caddy/Dockerfile"
  "tftpd-hpa|deploy/tftpd/Dockerfile"
  "agent-host|gateway/apps/agent-host/Dockerfile"
)
if $border_routers; then
  IMAGES+=(
    "wisun-br|deploy/wsbrd/Dockerfile"
    "openthread|deploy/openthread/Dockerfile"
  )
fi

built=()
for entry in "${IMAGES[@]}"; do
  name="${entry%%|*}" dockerfile="${entry#*|}"
  ref="${prefix}${name}:${tag}"
  echo "build-images: $ref and :latest (linux/$arch)"
  "$DOCKER" buildx build \
    --platform "linux/$arch" \
    -f "$ROOT/$dockerfile" \
    --build-arg VERSION="$version" \
    --build-arg REVISION="$revision" \
    ${labels[@]+"${labels[@]}"} \
    -t "$ref" \
    -t "${prefix}${name}:latest" \
    --load \
    "$ROOT"
  got="$("$DOCKER" image inspect --format '{{.Architecture}}' "$ref")"
  [[ "$got" == "$arch" ]] || die "$ref built as $got, expected $arch"
  built+=("$ref")
done

if $push; then
  for ref in "${built[@]}"; do "$DOCKER" push "$ref"; "$DOCKER" push "${ref%:*}:latest"; done
fi

if [[ -n "$manifest" ]]; then
  {
    printf '{\n  "format": "gateway-release/1",\n  "version": "%s",\n  "arch": "%s",\n  "images": [\n' "$version" "$arch"
    sep=""
    for ref in "${built[@]}"; do
      name="${ref##*/}" name="${name%:*}"
      # The digest the push gave this repository (an image pushed to several has one each).
      digest="$("$DOCKER" image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$ref" \
        | sed -n "s|^${ref%:*}@||p" | head -n 1)"
      [[ "$digest" == sha256:* ]] || die "no registry digest for $ref after the push"
      printf '%s    {"name": "%s", "ref": "%s", "digest": "%s"}' "$sep" "$name" "$ref" "$digest"
      sep=$',\n'
    done
    printf '\n  ]\n}\n'
  } > "$manifest"
  echo "build-images: release manifest in $manifest"
fi

if [[ -n "$bundle" ]]; then
  mkdir -p "$bundle"
  # Both tags, so a loaded bundle runs as compose.yml names it with no tag pinned.
  saved=()
  for ref in "${built[@]}"; do saved+=("$ref" "${ref%:*}:latest"); done
  "$DOCKER" save -o "$bundle/images.tar" "${saved[@]}"
  tar_sha256="$(openssl dgst -sha256 -r "$bundle/images.tar" | cut -d' ' -f1)"
  [[ "$tar_sha256" =~ ^[0-9a-f]{64}$ ]] || die "cannot hash $bundle/images.tar (needs openssl)"
  {
    printf '{\n  "format": "gateway-release-bundle/1",\n  "version": "%s",\n  "arch": "%s",\n  "images_sha256": "%s",\n  "images": [\n' "$version" "$arch" "$tar_sha256"
    sep=""
    for entry in "${IMAGES[@]}"; do
      name="${entry%%|*}" ref="${prefix}${entry%%|*}:${tag}"
      digest="$("$DOCKER" image inspect --format '{{.Id}}' "$ref")"
      printf '%s    {"name": "%s", "ref": "%s", "digest": "%s"}' "$sep" "$name" "$ref" "$digest"
      sep=$',\n'
    done
    printf '\n  ]\n}\n'
  } > "$bundle/manifest.json"
  echo "build-images: bundle in $bundle (manifest.json, images.tar)"
fi
