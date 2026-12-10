# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request models for authentication API endpoints.

These Pydantic models are used exclusively as router body parameters
for input validation.
"""

from src.core.shared.schemas.camel_model import CamelModel


class LoginRequest(CamelModel):
    """Login request schema."""

    username: str
    password: str


class AssertionRedeemRequest(CamelModel):
    """Body for redeeming a cloud-signed session assertion."""

    assertion: str
