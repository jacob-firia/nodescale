# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# A stock Debian 13 host in a container, for tests/it_install.sh: systemd as PID 1 with D-Bus and
# the tools a minimal Debian or Raspberry Pi OS Lite image has (iproute2), and nothing install.sh
# installs: no Docker, curl, jq or gnupg. It runs privileged, so the Docker daemon install.sh puts
# in it works; give its /var/lib/docker and /var/lib/containerd volumes of their own.
#
# Not a gateway image: nothing here ships.
FROM debian:13-slim@sha256:a72b4433de1cf7d6bae0c4cee74d0547f58601a643b3375f070c51600d63b6b2

RUN apt-get update \
    && apt-get install -y --no-install-recommends systemd=257.13-1~deb13u1 systemd-sysv dbus iproute2 \
    && rm -rf /var/lib/apt/lists/* \
    # Units a container has no use for, which would only fail.
    && systemctl mask systemd-firstboot.service systemd-udevd.service systemd-modules-load.service \
        sys-kernel-config.mount sys-kernel-debug.mount getty.target

STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
