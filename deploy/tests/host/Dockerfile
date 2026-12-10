# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# A Linux gateway host in a container, for tests: Debian 13 booting systemd, with journald, D-Bus
# and its own Docker daemon, so compose.yml runs unchanged (host networking, journald logging,
# host paths) inside it without touching the machine running the test. The Docker daemon inside
# needs the container to run privileged; give its /var/lib/docker a volume of its own.
#
# Used by tests/test_base_on_linux.sh. Not a gateway image: nothing here ships.
FROM debian:13-slim@sha256:a72b4433de1cf7d6bae0c4cee74d0547f58601a643b3375f070c51600d63b6b2

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        systemd=257.13-1~deb13u1 systemd-sysv dbus \
        docker.io=26.1.5+dfsg1-9+deb13u1 docker-cli=26.1.5+dfsg1-9+deb13u1 docker-compose=2.26.1-4 \
        iproute2 curl jq ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    # Units a container has no use for, which would only fail.
    && systemctl mask systemd-firstboot.service systemd-udevd.service systemd-modules-load.service \
        sys-kernel-config.mount sys-kernel-debug.mount getty.target \
    && systemctl enable docker.service

STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
