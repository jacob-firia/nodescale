# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Interfaces layer — HTTP adapters (routers, dependencies, request schemas).

This layer sits above features/shared/infra in the dependency graph.
It may import from features, shared, and infra.
Nothing in features, shared, or infra may import from here.
"""
