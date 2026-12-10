# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What the pack guide routes serve: each installed pack's agent topics."""

from typing import Literal, Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class PackTopicSummary(CamelModel):
    """One topic, without its body."""

    name: str = Field(description="The topic's name, which is its file's name")
    summary: str = Field(description="One line saying what the topic covers")
    kind: Optional[Literal["guide", "operation"]] = Field(
        default=None, description="'guide' for reading, 'operation' for a task with steps; null when unstated"
    )


class PackGuide(CamelModel):
    """An installed pack and the topics it ships for agents."""

    id: str = Field(description="The pack's id")
    topics: list[PackTopicSummary] = Field(description="The pack's topics in name order; empty when it ships none")


class PackTopicResponse(PackTopicSummary):
    """One topic in full."""

    pack_id: str = Field(description="The pack the topic belongs to")
    body: str = Field(description="The topic's Markdown, after its front matter")
