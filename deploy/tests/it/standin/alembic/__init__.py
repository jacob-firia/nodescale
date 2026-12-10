# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A stand-in for the one piece of Alembic the updater asks a gateway-server image about:
``alembic.script.ScriptDirectory`` (its heads and its revisions).

The stand-in's migrations are a chain h1, h2, ... up to its head (the head it migrates the
database to, see standin.py), so an image built with head h1 does not know a database at h2.
"""
