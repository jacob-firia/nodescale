# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""importable() answers for a module whose parent package is missing."""

from src.testing.imports import importable


def test_an_importable_module() -> None:
    assert importable("src.testing.imports")


def test_a_missing_module_in_a_present_package() -> None:
    assert not importable("src.testing.no_such_module")


def test_a_module_whose_parent_package_is_missing() -> None:
    assert not importable("no_such_package.child")
