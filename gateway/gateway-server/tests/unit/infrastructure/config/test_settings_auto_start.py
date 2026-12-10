# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for MESH_AUTO_START_LOOPS setting."""

import os

from src.infrastructure.config.settings import Settings, reset_settings


class TestMeshAutoStartLoops:
    """MESH_AUTO_START_LOOPS defaults to True and respects env override."""

    def setup_method(self) -> None:
        reset_settings()

    def teardown_method(self) -> None:
        os.environ.pop("MESH_AUTO_START_LOOPS", None)
        reset_settings()

    def test_defaults_to_true(self) -> None:
        settings = Settings()
        assert settings.MESH_AUTO_START_LOOPS is True

    def test_env_override_to_false(self) -> None:
        os.environ["MESH_AUTO_START_LOOPS"] = "false"
        settings = Settings()
        assert settings.MESH_AUTO_START_LOOPS is False
