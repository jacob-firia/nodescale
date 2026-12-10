# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Test support the framework ships for its own tests and a product's.

Test helpers live in the framework package, not in a ``tests`` package: a
product's tests keep the name ``tests``, so a helper reached as ``tests.<x>``
would resolve to whichever tree's ``tests`` comes first on ``sys.path``.
"""
