# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# TFTP for the mesh: nodes fetch firmware images from /srv/tftp, which gateway-server writes.
# Built by deploy/build-images.sh with the repository root as its context.
FROM debian:13-slim@sha256:a72b4433de1cf7d6bae0c4cee74d0547f58601a643b3375f070c51600d63b6b2

ARG VERSION=0.0.0
ARG REVISION=unknown
LABEL org.opencontainers.image.title="tftpd-hpa" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.licenses="Apache-2.0"

RUN apt-get update && apt-get install -y --no-install-recommends tftpd-hpa socat \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /srv/tftp

# Healthy when tftpd is bound to UDP port 69 (0x0045 in /proc/net/udp6).
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD grep -q ':0045 ' /proc/net/udp6

# socat bridges syslog to stdout so tftpd's verbose log reaches `docker logs`; exec makes tftpd
# PID 1, for signals. --secure serves /srv/tftp only, read-only.
ENTRYPOINT ["sh", "-c", \
  "rm -f /dev/log && socat -u UNIX-RECVFROM:/dev/log,mode=777,fork /proc/1/fd/1 & sleep 1 && \
   echo 'tftpd-hpa starting on UDP port 69' && \
   exec /usr/sbin/in.tftpd --foreground --verbose --retransmit 5000000 --user tftp --secure /srv/tftp"]
