# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Dependency providers for the site context."""

from typing import Any

from fastapi import Request


def get_site_view_model_use_case(request: Request) -> Any:
    """Return the wired get_site_view_model use case from app state."""
    return request.app.state.get_site_view_model
