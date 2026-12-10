# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""alembic.ini finds the migrations from wherever it is loaded.

The startup path, the stamp tool and the tests all load ``alembic.ini`` by its
own path. Its ``script_location`` must resolve against the file, not the
working directory, so the migrations are found whatever folder the process
runs in, and moving the gateway-server folder moves them with it.
"""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

pytestmark = pytest.mark.unit

GATEWAY_SERVER = Path(__file__).resolve().parents[4]
ALEMBIC_INI = GATEWAY_SERVER / "alembic.ini"


def test_migrations_resolve_against_the_ini_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    script = ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))
    assert Path(script.dir).resolve() == (GATEWAY_SERVER / "alembic").resolve()
    assert len(script.get_heads()) == 1
