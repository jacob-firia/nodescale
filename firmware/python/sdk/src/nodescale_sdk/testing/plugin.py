# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The pytest plugin ``nodescale app test`` loads: fixtures for testing a node application.

``node``
    A :class:`~nodescale_sdk.testing.Node` for the application under test, not yet started:
    the folder ``--nodescale-app`` names, else the nearest folder above the test file that holds
    an ``app.json``. Closed after the test.
``make_node``
    The same, as a factory taking ``Node``'s keyword arguments, for a test that needs another
    network, clock or library substitute.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from .node import Node


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--nodescale-app", default=None, help="the application's folder (default: found from the test)")


def _app_dir(request: pytest.FixtureRequest) -> str:
    named = request.config.getoption("--nodescale-app")
    if named:
        return os.path.abspath(named)
    here = os.path.dirname(os.path.abspath(str(request.path)))
    while True:
        if os.path.exists(os.path.join(here, "app.json")):
            return here
        parent = os.path.dirname(here)
        if parent == here:
            raise pytest.UsageError("no app.json above %s: pass --nodescale-app" % request.path)
        here = parent


@pytest.fixture
def make_node(request: pytest.FixtureRequest) -> Iterator[Callable[..., Node]]:
    made: list[Node] = []

    def make(**kwargs: Any) -> Node:
        node = Node(_app_dir(request), **kwargs)
        made.append(node)
        return node

    yield make
    for node in made:
        node.close()


@pytest.fixture
def node(make_node: Callable[..., Node]) -> Node:
    return make_node()
