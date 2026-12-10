# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI dependency for Store access."""

from typing import cast

from fastapi import Request

from src.infrastructure.errors import ApiError
from src.infrastructure.store.store import Store


async def get_store(request: Request) -> Store:
    """Retrieve the Store singleton from app.state.

    Raises:
        ApiError: 503 if Store not initialized.
    """
    try:
        store = request.app.state.store
        if store is None:
            raise ApiError(
                status=503,
                title="Service Unavailable",
                detail="Store not initialized",
                type_uri="urn:problem-type:service-unavailable",
            )
    except AttributeError as err:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail="Store initialization in progress",
            type_uri="urn:problem-type:service-unavailable",
        ) from err
    else:
        return cast(Store, store)
