# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Stand-in image for the updater's real-Docker test lane (see standin.py). BASE is passed by
# digest, so a build for another platform never retags the local python image.
ARG BASE=python:3.12-alpine
FROM ${BASE}
ARG STANDIN_VERSION=v1
ARG STANDIN_HEAD=h1
ARG STANDIN_BAD=0
ENV STANDIN_VERSION=${STANDIN_VERSION} STANDIN_HEAD=${STANDIN_HEAD} STANDIN_BAD=${STANDIN_BAD} \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# The real gateway-server runs as uid 1000 and owns /data.
RUN adduser -D -u 1000 iotgw && mkdir /data && chown 1000:1000 /data
COPY standin.py /standin.py
# The updater reads a gateway-server image's migrations with alembic's ScriptDirectory; this
# answers it.
COPY alembic/ /standin-lib/alembic/
ENV PYTHONPATH=/standin-lib
USER 1000
ENTRYPOINT ["python", "/standin.py"]
