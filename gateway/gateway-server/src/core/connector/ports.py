# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What the connector needs from outside the core: a way to POST a batch."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class Delivery:
    """How one POST went.

    ``status`` is the HTTP status, or None when no response came. ``reply`` is the response body
    when it was a JSON object of bounded size. ``error`` is a short reason for a failure that
    never contains the URL or the token.
    """

    status: int | None
    reply: dict[str, Any] | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.status is not None and 200 <= self.status < 300


class ConnectorTransport(Protocol):
    async def post(self, url: str, token: str, body: bytes) -> Delivery:
        """POST ``body`` (JSON) to ``url`` with ``Authorization: Bearer <token>`` when a token is set.

        Never raises: every failure is a Delivery with an ``error``.
        """
        ...
