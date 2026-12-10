# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The shared redaction helpers: one convention for every hidden value."""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from src.api.authz.redact import (
    REDACTED,
    redact_fields,
    redact_list,
    redact_str,
    should_redact,
)

pytestmark = pytest.mark.unit


class _Sample(BaseModel):
    secret: str | None = None
    addresses: list[str] = []
    port: int | None = None
    name: str = "kept"


def test_the_hidden_value_is_six_bullets() -> None:
    assert REDACTED == "•" * 6


@pytest.mark.parametrize(
    ("user", "hidden"),
    [
        ({"role": "viewer"}, True),
        ({"role": "operator"}, False),
        ({"role": "owner"}, False),
        ({"is_admin": False}, False),  # a legacy record reads as operator
        ({"is_admin": True}, False),
    ],
)
def test_only_a_viewer_is_redacted_for(user: dict[str, object], hidden: bool) -> None:
    assert should_redact(user) is hidden


def test_strings_and_lists() -> None:
    assert redact_str("abc") == REDACTED
    assert redact_str("") == ""
    assert redact_str(None) is None
    assert redact_list(["192.168.1.50/24", "fd00::1/64"]) == [REDACTED]
    assert redact_list([]) == []


def test_redact_fields_hides_the_named_fields_and_keeps_the_rest() -> None:
    value = "not-for-viewers"
    model = _Sample(secret=value, addresses=["10.0.0.1"], port=8883)
    hidden = redact_fields(model, strings=("secret",), lists=("addresses",), nulls=("port",))
    assert hidden == _Sample(secret=REDACTED, addresses=[REDACTED], port=None, name="kept")
    assert model.secret == value  # a copy: the original is untouched


def test_redact_fields_refuses_a_field_the_model_does_not_have() -> None:
    with pytest.raises(KeyError, match="nope"):
        redact_fields(_Sample(), strings=("nope",))
