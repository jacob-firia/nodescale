# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fake of ``nodescale``: the core's services. Its submodules load as the application imports them."""

from nodescale_sdk import API_VERSION as _API_VERSION

API_VERSION = _API_VERSION
