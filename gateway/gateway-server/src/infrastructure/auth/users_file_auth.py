# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Sign-in over a users file: the ``AuthManager`` with the file adapters it runs on."""

from __future__ import annotations

from pathlib import Path

from src.core.auth.use_cases.auth_service import AuthManager
from src.infrastructure.auth.auth_rules import pwd_context
from src.infrastructure.auth.file_user_repository import FileUserRepository
from src.infrastructure.auth.pending_codes_store import PendingCodesStore, pending_codes_path
from src.infrastructure.auth.setup_code_store import first_owner_setup


def users_file_auth(users_file: Path | str) -> AuthManager:
    """An ``AuthManager`` over *users_file*, the one-time codes and setup code beside it, hashing with Argon2."""
    return AuthManager(
        users=FileUserRepository(users_file),
        pending_codes=PendingCodesStore(pending_codes_path(users_file)),
        hasher=pwd_context,
        setup=first_owner_setup(users_file),
    )
