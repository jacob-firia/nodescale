# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The gateway's reverse proxy: Caddy with the gateway's Caddyfile and maintenance page in the
# image, so it updates like the other images rather than through a host bind mount. Built by
# deploy/build-images.sh with the repository root as its context.
#
# A deployment's extra routes go in /etc/caddy/routes.d/ and /etc/caddy/errors.d/, and extra
# sites in /etc/caddy/sites.d/ (see the Caddyfile), from an image built FROM this one or a
# read-only mount.
FROM caddy:2.8.4-alpine@sha256:af32e97399febea808609119bb21544d0265c58a02836576e32a2d082c262c17

ARG VERSION=0.0.0
ARG REVISION=unknown
LABEL org.opencontainers.image.title="caddy" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.licenses="Apache-2.0"

COPY deploy/caddy/Caddyfile /etc/caddy/Caddyfile
COPY deploy/caddy/maintenance.html /etc/caddy/maintenance.html
RUN mkdir -p /etc/caddy/routes.d /etc/caddy/errors.d /etc/caddy/sites.d

# A broken Caddyfile fails the build here instead of crash-looping on the gateway. For another
# architecture this runs under emulation.
RUN caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile

# The command, `caddy run --config /etc/caddy/Caddyfile --adapter caddyfile`, is the base
# image's; inheriting it keeps step with upstream.
