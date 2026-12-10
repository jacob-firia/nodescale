# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The Wi-SUN border router: wisun-br-linux (wsbrd), built from its source at a pinned tag, with the gateway's entrypoint. Built by deploy/build-images.sh --border-routers
# with the repository root as its context; under emulation for another architecture it takes
# about an hour.
#
# wisun-br-linux is under Silicon Labs' Master Software License Agreement, not this
# repository's licence: it is fetched and built here, and its LICENSE is in the image at
# /usr/local/share/doc/wsbrd/. Nothing of it is in this repository.
#
# The image holds no network credentials: the example ones wisun-br-linux publishes are known
# to everyone. A network's own are made at install (wsbrd/site-ca.sh) and mounted with
# wsbrd.conf.
ARG WSBRD_TAG=v2.10.2
ARG WSBRD_COMMIT=b0ff1b6e42c9ab1f6565193d86dce031c7a741cb

FROM debian:13@sha256:9c6e381421d0f48d1b8133e573f33c185ee16cbf505eda9c4a8a4791b25ea8a6 AS builder
ARG WSBRD_TAG
ARG WSBRD_COMMIT
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    ninja-build \
    pkg-config \
    libnl-3-dev \
    libnl-route-3-dev \
    libcap-dev \
    libsystemd-dev \
    libmbedtls-dev \
    git \
    lrzsz \
    cargo \
    libdbus-1-dev \
    ca-certificates

WORKDIR /src

# The tag, checked against its commit so a moved tag fails the build. Not set: AUTH_LEGACY
# (gone in v2.10) and libmosquitto (only for an external authenticator; the gateway runs the
# built-in one).
RUN git clone --depth 1 -b "${WSBRD_TAG}" https://github.com/SiliconLabs/wisun-br-linux.git . \
    && test "$(git rev-parse HEAD)" = "${WSBRD_COMMIT}"

RUN cargo fetch --manifest-path=tools/wsbrd_cli/Cargo.toml

# TARGETPLATFORM is set by buildx. ARMv7 builds for the Cortex-A53 of a Raspberry Pi 3 or 4.
ARG TARGETPLATFORM
RUN ARCH_FLAGS=""; \
    if [ "$TARGETPLATFORM" = "linux/arm/v7" ]; then \
      ARCH_FLAGS="-mcpu=cortex-a53"; \
    fi; \
    cmake -B build -S . \
      -G Ninja \
      -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_C_FLAGS="${ARCH_FLAGS}" \
      -DCMAKE_CXX_FLAGS="${ARCH_FLAGS}" \
      -DCMAKE_INTERPROCEDURAL_OPTIMIZATION=ON

RUN ninja -C build
# `ninja install` puts wisun-br-linux's published example certificates and keys (br_*.pem,
# ca_cert.pem, node_*.pem) in /usr/local/share/doc/wsbrd/examples/, which the runtime stage
# copies with the rest of /usr/local; a border router given them forms a network anyone holding
# the example node credentials can join. Delete every certificate and key it installed.
RUN ninja -C build install \
    && find /usr/local \( -name '*.pem' -o -name '*.key' \) -print -delete

FROM debian:13-slim@sha256:a72b4433de1cf7d6bae0c4cee74d0547f58601a643b3375f070c51600d63b6b2
ARG WSBRD_TAG
ARG WSBRD_COMMIT
ARG VERSION=0.0.0
ARG REVISION=unknown
LABEL org.opencontainers.image.title="wisun-br" \
      org.opencontainers.image.description="Silicon Labs wisun-br-linux ${WSBRD_TAG} with the gateway's entrypoint" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.wisun-br-linux.commit="${WSBRD_COMMIT}"

# libsystemd0 is the daemon's sd-bus; libdbus-1-3 is wsbrd_cli's, a separate binary.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libnl-3-200 \
    libnl-route-3-200 \
    libcap2 \
    libsystemd0 \
    libdbus-1-3 \
    libmbedtls21 \
    libcap2-bin \
    iproute2 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /usr/local /usr/local
# `ninja install` creates a wisun user and gives it /var/lib/wsbrd. The image has no such
# user and wsbrd keeps root (config/wsbrd.conf), so the folder is root's.
COPY --from=builder --chown=root:root /var/lib/wsbrd /var/lib/wsbrd
COPY --from=builder /etc/dbus-1/system.d /etc/dbus-1/system.d
COPY --from=builder /src/LICENSE /usr/local/share/doc/wsbrd/LICENSE

COPY deploy/wsbrd/tun0-mcast-routes.sh deploy/wsbrd/entrypoint.sh /usr/local/bin/
COPY deploy/wsbrd/config/wsbrd.conf /config/wsbrd.conf

RUN setcap "cap_net_admin,cap_net_bind_service,cap_net_raw=+ep" /usr/local/bin/wsbrd \
    && chmod +x /usr/local/bin/tun0-mcast-routes.sh /usr/local/bin/entrypoint.sh \
    && ldconfig

ENTRYPOINT [ "/usr/local/bin/entrypoint.sh" ]

# Never -D here: it is --delete-storage, which drops every node's keys on each start, and the
# whole mesh has to join again.
CMD [ "-F", "/config/wsbrd.conf" ]
