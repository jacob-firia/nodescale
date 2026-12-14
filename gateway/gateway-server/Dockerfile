# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The gateway-server image: the framework's gateway with the reference application (product id
# demo), its pack and its console. Build it with deploy/build-images.sh, which passes the
# version and revision; by hand, from the repository root:
#
#   docker buildx build -f gateway/gateway-server/Dockerfile --platform linux/arm64 --load .
#
# The build context is the repository root, and nothing is copied from outside it. Base images
# are pinned by digest, so an upstream rebuild under the same tag cannot change the image. Move
# a pin on purpose.

ARG NODE_IMAGE=node:22.22.0-bookworm-slim@sha256:dd9d21971ec4395903fa6143c2b9267d048ae01ca6d3ea96f16cb30df6187d94
ARG BUILD_PYTHON_IMAGE=python:3.11-trixie@sha256:70e8e937c1da72df1688e883a2108b0feff03381187fa78eca6d9b10df411320
ARG RUNTIME_PYTHON_IMAGE=python:3.11-slim-trixie@sha256:e41613d42d4891e4930f79523f93f81bbc7632584ec65e36ab055f41a800b41e

# ─── The console ──────────────────────────────────────────────────────────────
# Built on the build machine's own platform: the output is static files, the same for every
# target, so an arm64 image built on an amd64 machine never runs Node under emulation.
FROM --platform=$BUILDPLATFORM ${NODE_IMAGE} AS console
ENV CI=1 COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable
WORKDIR /src/gateway
# The web workspace's manifests first, so the install layer is reused while only sources change.
COPY gateway/package.json gateway/pnpm-lock.yaml gateway/pnpm-workspace.yaml gateway/.npmrc gateway/tsconfig.base.json gateway/turbo.json ./
# The console is the demo pack's web side, outside gateway/; the workspace lists it as
# ../packs/demo/web, and the Zigbee pack's page it composes as ../packs/zigbee/web.
COPY packs/demo/web/package.json /src/packs/demo/web/
COPY packs/zigbee/web/package.json /src/packs/zigbee/web/
COPY gateway/packages/core/web-platform/package.json packages/core/web-platform/
COPY gateway/shared/package.json shared/
COPY gateway/mesh-condition/package.json mesh-condition/
RUN pnpm install --frozen-lockfile --ignore-scripts --filter "@iot/demo-gateway-web..."
COPY packs/demo/web/ /src/packs/demo/web/
COPY packs/zigbee/web/ /src/packs/zigbee/web/
COPY gateway/packages/ packages/
COPY gateway/shared/ shared/
COPY gateway/mesh-condition/ mesh-condition/
# The typed API clients are generated from the gateway's OpenAPI snapshot, not from a server.
COPY gateway/gateway-server/tests/snapshots/demo.openapi.json gateway-server/tests/snapshots/
RUN pnpm --filter "@iot/demo-gateway-web..." --if-present run generate:api \
    && pnpm --filter @iot/demo-gateway-web run build \
    && find /src/packs/demo/web/dist -name '*.map' -delete

# ─── The Python environment ───────────────────────────────────────────────────
FROM ${BUILD_PYTHON_IMAGE} AS builder
RUN pip install --quiet uv==0.6.10
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY gateway/gateway-server/pyproject.toml gateway/gateway-server/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY gateway/gateway-server/src/ ./src/
COPY shared/ ./shared/
# src/mesh/ links into the repository's shared/ folder (../../../../shared/...), which climbs
# past / from /app/src/mesh. Point each at the copy in /app/shared instead, keeping its path
# below shared/.
RUN for link in $(find src/mesh -maxdepth 1 -type l); do \
        target=$(readlink "$link"); ln -sf "../../shared/${target#*/shared/}" "$link"; \
    done
# Editable install: the environment's .pth names /app, so src/ is imported where it sits and
# paths found from __file__ (the console beside src/) are the same as in a checkout.
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev
# Every pack's folder: its manifest, agent topics and spec. A pack's web source is built into
# the console stage's output, so the image leaves it out.
COPY packs/ ./packs/
RUN find packs -mindepth 2 -maxdepth 2 -type d -name web -exec rm -r {} +

# ─── The runtime ──────────────────────────────────────────────────────────────
FROM ${RUNTIME_PYTHON_IMAGE}

ENV DEBIAN_FRONTEND=noninteractive
# Network tools the gateway's diagnostics run: ip, ping, netstat, ethtool and dig.
RUN apt-get update && apt-get install --no-install-recommends -y \
    libcap2-bin \
    iproute2 \
    iputils-ping \
    net-tools \
    ethtool \
    dnsutils \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONHASHSEED=random \
    PYTHONIOENCODING=utf-8 \
    PYTHONOPTIMIZE=2 \
    PYTHONDEBUG=0

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"
COPY --from=builder /app/src/ ./src/
COPY --from=builder /app/shared/ ./shared/
COPY --from=builder /app/packs/ ./packs/
COPY gateway/gateway-server/alembic.ini ./
COPY gateway/gateway-server/alembic/ ./alembic/
COPY --from=console /src/packs/demo/web/dist/ ./web-build/
RUN bad=$(find src shared packs -type l ! -exec test -e {} \; -print) && [ -z "$bad" ] \
    || { echo "Dangling symlinks in image: $bad" >&2; exit 1; }

# The product this image serves. src.cli.serve.run serves the reference application only and
# refuses any other value.
ENV GATEWAY_PRODUCT=demo
# State that must outlive the container lives on the data volume: the users file, the
# operator's firmware settings and the outbound connector's settings and queue.
ENV AUTH_USERS_FILE=/data/users.json \
    FIRMWARE_SETTINGS_PATH=/data/firmware_settings.json \
    CONNECTOR_SETTINGS_PATH=/data/connector.json \
    PACKS_ROOT=/app/packs

ARG VERSION=unknown
ARG REVISION=unknown
LABEL org.opencontainers.image.title="gateway-server" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.licenses="Apache-2.0"

RUN mkdir -p /data /app/logs /app/run && \
    useradd -m -u 1000 -s /bin/bash iotgw && \
    chown -R iotgw:iotgw /app /data
USER iotgw

# Documentation only: the gateway runs with host networking.
EXPOSE 8000 5683/udp 2112/udp 8683/udp

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python -c "import os, urllib.request; \
    urllib.request.urlopen('http://localhost:%s/api/health' % os.environ.get('API_PORT', '8000'))" || exit 1

ENTRYPOINT ["python", "-m", "src.cli.serve.run"]
