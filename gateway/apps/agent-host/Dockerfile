# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The agent host's image: Node and the agent host, nothing else. Build it with
# deploy/build-images.sh, which passes the version and revision; by hand, from the repository
# root:
#
#   docker buildx build -f gateway/apps/agent-host/Dockerfile --platform linux/arm64 --load .
#
# The build context is the repository root. The code is plain JavaScript with no native
# modules, so it is built once on the build machine's own platform and copied into a runtime
# of the target's: an arm64 image built on an amd64 machine never runs Node under emulation.

ARG NODE_IMAGE=node:22.22.0-bookworm-slim@sha256:dd9d21971ec4395903fa6143c2b9267d048ae01ca6d3ea96f16cb30df6187d94

FROM --platform=$BUILDPLATFORM ${NODE_IMAGE} AS build
ENV CI=1 COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable
WORKDIR /src/platform
# The manifests first, so the install layer is reused while only sources change.
COPY gateway/package.json gateway/pnpm-lock.yaml gateway/pnpm-workspace.yaml gateway/.npmrc gateway/tsconfig.base.json ./
COPY gateway/apps/agent-host/package.json apps/agent-host/
COPY gateway/packages/core/agent/package.json packages/core/agent/
COPY gateway/packages/core/web-platform/package.json packages/core/web-platform/
COPY gateway/shared/package.json shared/
COPY gateway/mesh-condition/package.json mesh-condition/
RUN pnpm install --frozen-lockfile --ignore-scripts --filter "@iot/agent-host..."
COPY gateway/packages/core/agent/ packages/core/agent/
COPY gateway/apps/agent-host/ apps/agent-host/
RUN pnpm --filter @iot/agent-core run build \
    && pnpm --filter @iot/agent-host run build \
    && pnpm --filter @iot/agent-host deploy --prod /out \
    && find /out -name '*.map' -delete

FROM ${NODE_IMAGE}
ARG VERSION=unknown
ARG REVISION=unknown
LABEL org.opencontainers.image.title="agent-host" \
      org.opencontainers.image.description="The gateway's MCP endpoint for AI assistants" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.licenses="Apache-2.0"
ENV NODE_ENV=production \
    NODESCALE_GATEWAY_URL=http://127.0.0.1:8080 \
    AGENT_HOST_BIND=127.0.0.1 \
    AGENT_HOST_PORT=8090 \
    AGENT_HOST_ALLOWED_HOSTS=
WORKDIR /app
COPY --from=build --chown=node:node /out/ ./
USER node
# A small heap: the host holds one request's server at a time and nothing between requests.
CMD ["node", "--max-old-space-size=96", "dist/main.js"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["node", "-e", "fetch('http://' + process.env.AGENT_HOST_BIND + ':' + process.env.AGENT_HOST_PORT + '/healthz').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]
