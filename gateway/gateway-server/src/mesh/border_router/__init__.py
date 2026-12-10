# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The border-router seam: one contract, one adapter per stack, one factory.

``contract`` defines ``BorderRouterAdapter`` and the types it speaks. The
concrete adapters (``wsbrd``, ``mock``) are named only by ``factory``, which
reads the ``BORDER_ROUTER`` setting and builds the one this gateway runs —
import-linter holds everything else to the contract.
"""
