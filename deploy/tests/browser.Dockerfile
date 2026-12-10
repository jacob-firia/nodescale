# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The no-egress test's browser: Playwright's image (Chromium and its libraries, no Python
# package) with the matching playwright package. Built by test_no_egress.sh before the network
# goes dark; the test itself runs with no route out.
FROM mcr.microsoft.com/playwright/python:v1.55.0-noble@sha256:640d578aae63cfb632461d1b0aecb01414e4e020864ac3dd45a868dc0eff3078
RUN pip install --no-cache-dir --break-system-packages playwright==1.55.0
