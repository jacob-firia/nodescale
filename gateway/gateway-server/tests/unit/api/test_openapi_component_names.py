# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every schema in the reference application's API description has its own name.

Two models with the same class name make FastAPI name both after their modules
(``src__api__schemas__dev__mocknet_schemas__Name``), and the generated client then
carries those names. A component name holding a module path means two models
share a name: rename one of them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

DEMO_OPENAPI = Path(__file__).resolve().parents[3] / "tests" / "snapshots" / "demo.openapi.json"

#: A module path as FastAPI spells it in a name: the package root, then ``__``.
_MODULE_QUALIFIED = re.compile(r"(?:^|_)src__")


def test_no_component_name_is_qualified_by_its_module() -> None:
    names = json.loads(DEMO_OPENAPI.read_text())["components"]["schemas"]
    qualified = sorted(name for name in names if _MODULE_QUALIFIED.search(name))
    assert not qualified, f"schemas named after their modules (two models share a name): {qualified}"


@pytest.mark.parametrize(
    ("name", "qualified"),
    [
        ("src__api__schemas__dev__mocknet_schemas__MockNetCommissionRequest", True),
        ("ApiResponse_src__core__devices__schemas__node__NodeDetail_", True),
        ("ApiResponse_PaginatedList_NodeSummaryFlat__", False),
        ("NodeDetail", False),
    ],
)
def test_the_check_tells_a_module_path_from_a_generic_name(name: str, qualified: bool) -> None:
    assert (_MODULE_QUALIFIED.search(name) is not None) is qualified
