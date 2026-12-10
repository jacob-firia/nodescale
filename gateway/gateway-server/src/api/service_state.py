# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The refusal to put a node in or out of service when its kind has no service state."""

from __future__ import annotations

from src.infrastructure.errors.base_exceptions import ApiError


class NoServiceStateError(ApiError):
    """A node's kind declares that it is not put in or out of service (409).

    Its problem type names no kind. A product whose clients already know this
    refusal by another problem type keeps that name by registering an exception
    handler for this class, which is found before the generic ``ApiError`` one.
    """

    TYPE_URI = "urn:problem-type:no-service-state"

    def __init__(self, node_id: str, device_type: str) -> None:
        super().__init__(
            status=409,
            title="Conflict",
            detail=(
                f"Node {node_id} is a {device_type}, which is not put in or out of service; "
                "commissioned state does not apply to it"
            ),
            type_uri=self.TYPE_URI,
        )
        self.node_id = node_id
        self.device_type = device_type
