# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node already exists exception."""

from .node_error import NodeError


class NodeAlreadyExistsError(NodeError):
    """Node already exists (duplicate device_id)."""

    def __init__(self, device_id: str):
        self.device_id = device_id
        super().__init__(f"Node already exists with device_id: {device_id}")
