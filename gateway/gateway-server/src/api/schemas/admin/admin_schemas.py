# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Admin feature Pydantic schemas."""

from src.core.shared.schemas.camel_model import CamelModel


class AdminTestResponse(CamelModel):
    """Response for admin test endpoint."""

    message: str
    user: str
    is_admin: bool
