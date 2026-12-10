# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# OpenThread radio service: ot-daemon + ot-ctl for a Thread gateway. Built by
# deploy/build-images.sh --border-routers with the repository root as its context.
#
# The gateway's Thread radio is an RCP (radio co-processor) on a UART; this
# image is the host half. ot-daemon owns the RCP over Spinel, runs the Thread
# stack, and brings up the wpan0 interface that gateway-server reaches nodes
# through. ot-ctl (and gateway-server, which speaks the same socket protocol)
# drives it.
#
# Why ot-daemon and not otbr-agent: this gateway needs a Thread interface on its
# own host, diagnostics, and nothing else. otbr-agent adds border routing onto
# the LAN (router advertisements on eth0, iptables/ipset rules, mDNS/SRP
# proxying, a REST and D-Bus API) — all of which would run in the host network
# namespace of a box that sits on a customer's network, and none of which the
# gateway uses: gateway-server is on the same host, talks to nodes over wpan0,
# and is the only thing that ever talks to them. See README.md.
#
# The insecure dev default, a well-known network key used when OT_NETWORK_KEY is
# unset, is in entrypoint.sh, which logs a warning whenever it is used.
#
# Targets:
#   (default)   the runtime image compose.yml runs
#   simulation  the runtime image plus a simulated RCP and a simulated Thread
#               node, for tests of the gateway server against a live daemon.
#               Never deployed.
#
# The OpenThread version is pinned by commit. The RCP firmware on the radio
# must speak a compatible Spinel/RCP API; build it from a matching OpenThread
# (or the radio vendor's OpenThread SDK) release. Bump both together.

# v2026.09.0
ARG OPENTHREAD_COMMIT=5c8c318627954c99cd1a957a290bbd4b1027d04b

# The checkout is the same for every architecture, so it runs once, natively
# on the build host, and both architectures copy it: one fetch from GitHub per
# build instead of one per architecture under QEMU.
FROM --platform=$BUILDPLATFORM debian:13@sha256:9c6e381421d0f48d1b8133e573f33c185ee16cbf505eda9c4a8a4791b25ea8a6 AS fetch
ARG OPENTHREAD_COMMIT
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
# A commit, not a branch: fetch exactly that object, then its one submodule
# (mbedtls, and the framework mbedtls itself pins) at the commits OpenThread pins.
RUN git init -q . \
    && git remote add origin https://github.com/openthread/openthread.git \
    && git fetch -q --depth 1 origin "${OPENTHREAD_COMMIT}" \
    && git checkout -q FETCH_HEAD \
    && git submodule update -q --init --recursive --depth 1

FROM debian:13@sha256:9c6e381421d0f48d1b8133e573f33c185ee16cbf505eda9c4a8a4791b25ea8a6 AS source
ENV DEBIAN_FRONTEND=noninteractive
# git: OpenThread's CMake reads its version string from the checkout.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    ninja-build \
    git \
    python3 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=fetch /src /src
WORKDIR /src
COPY deploy/openthread/build-ot.sh /usr/local/bin/build-ot.sh

FROM source AS host-build
RUN build-ot.sh host

FROM source AS sim-build
RUN build-ot.sh simulation

FROM debian:13-slim@sha256:a72b4433de1cf7d6bae0c4cee74d0547f58601a643b3375f070c51600d63b6b2 AS runtime
ARG OPENTHREAD_COMMIT
ARG VERSION=0.0.0
ARG REVISION=unknown
LABEL org.opencontainers.image.title="openthread" \
      org.opencontainers.image.description="OpenThread ot-daemon + ot-ctl radio service" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.openthread.commit="${OPENTHREAD_COMMIT}"
# iproute2: the entrypoint reads wpan0's state. gpiod: the RCP reset pulse.
RUN apt-get update && apt-get install -y --no-install-recommends \
    iproute2 \
    gpiod \
    && rm -rf /var/lib/apt/lists/*
COPY --from=host-build /out/bin/ /usr/local/bin/
COPY deploy/openthread/entrypoint.sh deploy/openthread/rcp-reset.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/rcp-reset.sh \
    && mkdir -p /run/openthread /var/lib/openthread \
    && echo "${OPENTHREAD_COMMIT}" > /etc/openthread-commit
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]

FROM runtime AS simulation
# python3 + cbor2 let the sim test run gateway-server's own adapter and
# advertisement code inside this container, against the live daemon.
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    python3-cbor2 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=sim-build /out/bin/ /usr/local/bin/

# Last, so a plain `docker build` produces the deployable image.
FROM runtime
