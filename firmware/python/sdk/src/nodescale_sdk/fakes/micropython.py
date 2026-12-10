# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fake of ``micropython``: only ``const``, which the generated set modules use."""


def const(value):
    return value
