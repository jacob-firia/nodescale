# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Who a note says wrote it.

``get_actor()`` is a contextvar set by AuthMiddleware, and it defaults to the
string ``"unknown"`` when nobody authenticated. That default is fine for audit
rows, where "unknown" is a meaningful entry in a log — but a note's author is
rendered as a **byline** on a card, and a byline reading "Set by unknown" claims
a person named unknown wrote it. The absence has to survive as an absence, so
the card can say "system".

The e2e suite runs under dev auth and therefore only ever sees the populated
case; this is where the empty one is pinned.
"""

from __future__ import annotations

import pytest

from src.api.routers.node_routes_notes import _resolve_author
from src.infrastructure.server.request_context import actor_var

pytestmark = pytest.mark.unit


class TestWhenNobodyAuthenticated:
    def test_the_sentinel_becomes_an_absence(self) -> None:
        token = actor_var.set("unknown")
        try:
            assert _resolve_author() is None
        finally:
            actor_var.reset(token)

    def test_an_empty_actor_becomes_an_absence(self) -> None:
        token = actor_var.set("")
        try:
            assert _resolve_author() is None
        finally:
            actor_var.reset(token)


class TestWhenSomebodyDid:
    @pytest.mark.parametrize("actor", ["alice", "carol", "dev"])
    def test_the_username_is_carried_through(self, actor: str) -> None:
        token = actor_var.set(actor)
        try:
            assert _resolve_author() == actor
        finally:
            actor_var.reset(token)

    def test_a_username_that_merely_contains_the_sentinel_is_kept(self) -> None:
        """The mapping is an exact match, not a substring one — "unknown-user"
        is somebody's login, not the absence of one."""
        token = actor_var.set("unknown-user")
        try:
            assert _resolve_author() == "unknown-user"
        finally:
            actor_var.reset(token)
